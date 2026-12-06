"""Run one PDF extraction attempt and publish its validated preview."""

import hashlib
import re
from datetime import datetime
from decimal import Decimal
from time import monotonic

from app.api.schemas.pdf_imports import ImportIssue, ImportPreview, PreviewField, SourceReference
from app.services.pdf_parser import MAX_BYTES, MESSAGES, ExtractionError, extract_in_subprocess
from app.services.pdf_provider import (
    AssignmentExtraction,
    FakeProvider,
    GeminiProvider,
    PdfProvider,
)

ATTEMPT_SECONDS = 90
PARSE_SECONDS = 30
CONTACT_PATTERN = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
SECRET_LINE_PATTERN = re.compile(
    r"(?im)^\s*(?:api[ _-]?key|password|access[ _-]?token|secret)\s*[:=].*$"
)
FAILURE_MESSAGES = {
    **MESSAGES,
    "SOURCE_UNAVAILABLE": "The original PDF is missing. Upload it again.",
    "SOURCE_HASH_MISMATCH": "The original PDF failed its integrity check. Upload it again.",
    "AI_UNAVAILABLE": "The extraction service is temporarily unavailable. Try again.",
    "AI_TIMEOUT": "The extraction service timed out. Try again.",
    "AI_REQUEST_REJECTED": "The extraction service rejected this request.",
    "AI_INVALID_OUTPUT": "The extraction service returned invalid data. Review or retry the import.",
    "AI_INCOMPLETE_OUTPUT": "The extraction ended without a complete preview.",
    "OWNER_NO_LONGER_ELIGIBLE": "The owner can no longer process an import for this class.",
}


def _redacted_pages(pages):
    return {
        index: SECRET_LINE_PATTERN.sub("[removed]", CONTACT_PATTERN.sub("[removed]", page))
        for index, page in enumerate(pages, start=1)
        if page
    }


ANSWER_LINE = re.compile(
    r"(?:answer(?:\s+key)?|correct\s+answer|đáp\s+án(?:\s+đúng)?)\s*[:=]\s*(.+)",
    re.IGNORECASE,
)


def _answer_in_source(field, pages, options=None):
    if field.source is None:
        return False
    excerpt = " ".join(field.source.excerpt.split())
    for line in pages.get(field.source.page, "").splitlines():
        line = " ".join(line.split())
        match = ANSWER_LINE.fullmatch(line)
        if not match or line not in excerpt:
            continue
        choice = match[1].rstrip(".").casefold()
        if options is None:
            accepted = {"true", "đúng"} if field.value else {"false", "sai"}
        else:
            index = field.value - 1
            accepted = {str(index + 1), chr(ord("a") + index), options[index].strip().casefold()}
        if choice in accepted:
            return True
    return False


def _validated_preview(extraction, pages, blank_pages):
    issues = [
        ImportIssue(
            code="PAGE_WITHOUT_TEXT",
            message="This page has no text. Review it manually.",
            page=page,
        )
        for page in blank_pages
    ]

    def mark(code, message, field):
        issues.append(ImportIssue(code=code, message=message, field=field))

    def fields(model, names, prefix=""):
        values = {}
        for name in names:
            evidence = getattr(model, name)
            if evidence is None:
                mark(
                    "REVIEW_REQUIRED",
                    "Missing or unclear in the PDF. Review this field.",
                    prefix + name,
                )
                values[name] = PreviewField(value=None, origin="PDF")
                continue
            page = pages.get(evidence.page, "")
            excerpt = " ".join(evidence.excerpt.split())
            if not excerpt or excerpt not in " ".join(page.split()):
                mark(
                    "SOURCE_NOT_VERIFIED",
                    "The source excerpt could not be verified.",
                    prefix + name,
                )
                values[name] = PreviewField(value=None, origin="PDF")
                continue
            values[name] = PreviewField(
                value=evidence.value,
                origin="PDF",
                source=SourceReference(page=evidence.page, excerpt=evidence.excerpt),
            )
        return values

    if isinstance(extraction, AssignmentExtraction):
        names = ["title", "instructions", "mode", "maxScore", "dueAt"]
        values = fields(extraction, names)
        deadline = values["dueAt"]
        if isinstance(deadline.value, str) and deadline.source is not None:
            literal = deadline.value.strip()
            parsed = None
            if literal in deadline.source.excerpt and re.fullmatch(
                r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?\s*(?:Z|[+-]\d{2}:\d{2}|UTC)", literal
            ):
                try:
                    parsed = (
                        datetime.fromisoformat(literal.removesuffix("UTC").rstrip() + "+00:00")
                        if literal.endswith("UTC")
                        else datetime.fromisoformat(literal)
                    )
                except ValueError:
                    pass
            if parsed is None or parsed.tzinfo is None:
                values["dueAt"] = PreviewField(value=None, origin="PDF", source=deadline.source)
                mark(
                    "DEADLINE_REVIEW_REQUIRED",
                    "Confirm the date, time and time zone from the source.",
                    "dueAt",
                )
            else:
                values["dueAt"] = PreviewField(
                    value=parsed.isoformat(), origin="PDF", source=deadline.source
                )
        if values["mode"].value == "GROUP":
            values.update(fields(extraction, ["minGroupSize", "maxGroupSize"]))
            low, high = values["minGroupSize"].value, values["maxGroupSize"].value
            if low is not None and high is not None and low > high:
                mark("INVALID_GROUP_RANGE", "The group size range is inconsistent.", "minGroupSize")
                values["minGroupSize"] = values["maxGroupSize"] = PreviewField(
                    value=None, origin="PDF"
                )
        return ImportPreview(fields=values), issues

    questions = []
    for index, question in enumerate(extraction.questions, start=1):
        prefix = f"questions.{index}."
        values = fields(question, ["type", "text", "points"], prefix)
        score = values["points"]
        if score.value is not None:
            points = Decimal(str(score.value))
            if points > Decimal("999.99") or points != points.quantize(Decimal("0.01")):
                values["points"] = PreviewField(value=None, origin="PDF", source=score.source)
                mark(
                    "INVALID_POINTS",
                    "Enter a question score up to 999.99 with at most two decimal places.",
                    prefix + "points",
                )
        kind = values["type"].value
        if kind == "SINGLE_CHOICE":
            values.update(fields(question, ["options", "correctOption"], prefix))
            options, answer = values["options"].value, values["correctOption"].value
            if options is not None and (
                len(options) < 2
                or any(not option.strip() for option in options)
                or len({option.strip().casefold() for option in options}) != len(options)
            ):
                mark(
                    "INVALID_CHOICES",
                    "At least two distinct choices are required.",
                    prefix + "options",
                )
            if question.correctAnswer is not None or (
                answer is not None and (options is None or answer > len(options))
            ):
                values["correctOption"] = PreviewField(
                    value=None, origin="PDF", source=values["correctOption"].source
                )
                mark(
                    "INVALID_ANSWER",
                    "The answer conflicts with the question type or choices.",
                    prefix + "correctOption",
                )
        elif kind == "TRUE_FALSE":
            values.update(fields(question, ["correctAnswer"], prefix))
            if question.correctOption is not None:
                values["correctAnswer"] = PreviewField(
                    value=None, origin="PDF", source=values["correctAnswer"].source
                )
                mark("INVALID_ANSWER", "Conflicting true/false answer.", prefix + "correctAnswer")
        elif kind == "UNSUPPORTED":
            mark(
                "UNSUPPORTED_QUESTION",
                "Only single-choice and true/false questions can be saved.",
                prefix + "type",
            )
        if kind in ("SINGLE_CHOICE", "TRUE_FALSE"):
            answer_key = "correctOption" if kind == "SINGLE_CHOICE" else "correctAnswer"
            evidence = values[answer_key]
            choices = values["options"].value if kind == "SINGLE_CHOICE" else None
            if evidence.value is not None and not _answer_in_source(evidence, pages, choices):
                values[answer_key] = PreviewField(value=None, origin="PDF", source=evidence.source)
                mark(
                    "REVIEW_REQUIRED",
                    "Confirm the answer from an explicit answer line.",
                    prefix + answer_key,
                )
        questions.append(values)

    values = fields(extraction, ["title", "totalPoints"])
    if not questions:
        mark("NO_QUESTIONS", "No questions were identified. Review the PDF.", "questions")
    total = values["totalPoints"].value
    points = [question["points"].value for question in questions]
    if total is not None and points and all(point is not None for point in points):
        if sum(Decimal(str(point)) for point in points) != Decimal(str(total)):
            mark(
                "POINTS_MISMATCH",
                "Question points do not add up to the stated total.",
                "totalPoints",
            )
    return ImportPreview(fields=values, questions=questions), issues


def configured_provider(settings) -> PdfProvider:
    if settings.pdf_provider == "fake":
        return FakeProvider()
    if settings.pdf_provider == "gemini" and settings.gemini_api_key.get_secret_value().strip():
        return GeminiProvider(settings.gemini_model, settings.gemini_api_key)
    raise ValueError("The PDF worker requires an enabled provider and, for Gemini, an API key.")


def process_one(service, provider: PdfProvider) -> int:
    claimed = service.claim_next()
    if claimed is None:
        return 0
    job_id, token = claimed
    deadline = monotonic() + ATTEMPT_SECONDS
    try:
        source = service.leased_source(job_id, token)
        if source is None:
            raise ExtractionError("OWNER_NO_LONGER_ELIGIBLE")
        kind, key, expected_hash = source
        try:
            with service.storage.path_for(key).open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
        except FileNotFoundError:
            raise ExtractionError("SOURCE_UNAVAILABLE") from None
        if len(data) > MAX_BYTES:
            raise ExtractionError("PDF_TOO_LARGE")
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise ExtractionError("SOURCE_HASH_MISMATCH")
        raw_pages = extract_in_subprocess(data, min(PARSE_SECONDS, deadline - monotonic()))
        pages = _redacted_pages(raw_pages)
        if service.leased_source(job_id, token) is None:
            raise ExtractionError("OWNER_NO_LONGER_ELIGIBLE")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ExtractionError("AI_TIMEOUT", retryable=True)
        extraction = provider.extract(kind, pages, timeout=remaining)
        preview, issues = _validated_preview(
            extraction, pages, [index for index, text in enumerate(raw_pages, start=1) if not text]
        )
        if monotonic() > deadline:
            raise ExtractionError("AI_TIMEOUT", retryable=True)
        service.record_extraction(job_id, token, preview=preview, issues=issues)
    except ExtractionError as error:
        service.record_extraction(
            job_id,
            token,
            preview=None,
            issues=[ImportIssue(code=error.code, message=FAILURE_MESSAGES[error.code])],
            failure_code=error.code,
            retryable=error.retryable,
        )
    return 1
