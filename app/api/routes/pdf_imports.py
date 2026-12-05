from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, Path, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.api.dependencies import ActorDep, MutationActorDep, VersionDep, set_etag
from app.api.routes.assignments import OfferingId
from app.api.schemas.pdf_imports import (
    ConfirmImport,
    GroupBounds,
    ImportJob,
    ImportKind,
    ImportReceipt,
)
from app.services.pdf_import_service import PdfImportService

router = APIRouter(
    prefix="/offerings/{offeringId}/pdf-imports",
    tags=["pdf-imports"],
    responses={
        400: {"description": "Invalid request"},
        401: {"description": "Session required"},
        403: {"description": "Permission or CSRF check failed"},
        404: {"description": "Import or class not found"},
        409: {"description": "Import state or request conflicts"},
    },
)

JobId = Annotated[int, Path(alias="jobId", ge=1, le=2147483647)]
RequestKey = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9._:-]{1,128}$")]
VERSIONED = {
    410: {"description": "Import expired"},
    412: {"description": "ETag is stale"},
    422: {"description": "The reviewed data is not valid"},
}
ETAG = {"schema": {"type": "string"}, "description": "Current import version"}
CACHE = {"schema": {"type": "string"}, "description": "private, no-store"}


def _service(request: Request) -> PdfImportService:
    return PdfImportService(
        request.app.state.database, request.app.state.settings.private_files_dir
    )


Service = Annotated[PdfImportService, Depends(_service)]


def _job_response(response, view):
    set_etag(response, view["version"])
    response.headers["Cache-Control"] = "private, no-store"
    return view


@router.post(
    "",
    operation_id="createPdfImport",
    status_code=202,
    response_model=ImportJob,
    responses={
        202: {"headers": {"ETag": ETAG, "Cache-Control": CACHE}},
        413: {"description": "PDF exceeds 10 MiB"},
        422: {"description": "Input is not a PDF"},
    },
)
def create_pdf_import(
    offering_id: OfferingId,
    actor: MutationActorDep,
    response: Response,
    service: Service,
    key: RequestKey,
    kind: Annotated[ImportKind, Form()],
    file: Annotated[UploadFile, File()],
):
    view = service.create(actor, offering_id, kind, key, file.filename, file.file)
    response.headers["Location"] = f"/api/v1/offerings/{offering_id}/pdf-imports/{view['jobId']}"
    return _job_response(response, view)


@router.get(
    "/{jobId}",
    operation_id="getPdfImport",
    response_model=ImportJob,
    responses={200: {"headers": {"ETag": ETAG, "Cache-Control": CACHE}}},
)
def get_pdf_import(
    offering_id: OfferingId, job_id: JobId, actor: ActorDep, response: Response, service: Service
):
    return _job_response(response, service.get(actor, offering_id, job_id))


@router.get(
    "/{jobId}/source",
    operation_id="downloadPdfImportSource",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
            "headers": {"Cache-Control": CACHE},
        },
        410: {"description": "Source expired"},
    },
)
def download_pdf_import_source(
    offering_id: OfferingId, job_id: JobId, actor: ActorDep, service: Service
):
    stream, filename, size = service.source(actor, offering_id, job_id)
    return StreamingResponse(
        iter(lambda: stream.read(64 * 1024), b""),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            "Content-Length": str(size),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
        background=BackgroundTask(stream.close),
    )


@router.post(
    "/{jobId}/retry",
    operation_id="retryPdfImport",
    response_model=ImportJob,
    responses={**VERSIONED, 200: {"headers": {"ETag": ETAG, "Cache-Control": CACHE}}},
)
def retry_pdf_import(
    offering_id: OfferingId,
    job_id: JobId,
    actor: MutationActorDep,
    version: VersionDep,
    response: Response,
    service: Service,
):
    return _job_response(response, service.retry(actor, offering_id, job_id, version))


@router.post(
    "/{jobId}/group-plan",
    operation_id="planPdfImportGroups",
    response_model=ImportJob,
    responses={**VERSIONED, 200: {"headers": {"ETag": ETAG, "Cache-Control": CACHE}}},
)
def plan_pdf_import_groups(
    offering_id: OfferingId,
    job_id: JobId,
    body: GroupBounds,
    actor: MutationActorDep,
    version: VersionDep,
    response: Response,
    service: Service,
):
    return _job_response(response, service.group_plan(actor, offering_id, job_id, version, body))


@router.post(
    "/{jobId}/confirm",
    operation_id="confirmPdfImport",
    status_code=201,
    response_model=ImportReceipt,
    responses=VERSIONED,
)
def confirm_pdf_import(
    offering_id: OfferingId,
    job_id: JobId,
    body: ConfirmImport,
    actor: MutationActorDep,
    version: VersionDep,
    key: RequestKey,
    service: Service,
    response: Response,
):
    response.headers["Cache-Control"] = "private, no-store"
    return service.confirm(actor, offering_id, job_id, version, key, body)
