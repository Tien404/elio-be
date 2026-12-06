from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Path, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.api.dependencies import ActorDep, MutationActorDep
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
ACTION_RESPONSES = {
    410: {"description": "Import expired"},
    422: {"description": "The reviewed data is not valid"},
}
CACHE = {"schema": {"type": "string"}, "description": "private, no-store"}


def _service(request: Request) -> PdfImportService:
    return PdfImportService(
        request.app.state.database, request.app.state.settings.private_files_dir
    )


Service = Annotated[PdfImportService, Depends(_service)]


def _job_response(response: Response, view: dict):
    response.headers["Cache-Control"] = "private, no-store"
    return view


@router.post(
    "",
    operation_id="createPdfImport",
    status_code=202,
    response_model=ImportJob,
    responses={
        202: {"headers": {"Cache-Control": CACHE}},
        413: {"description": "PDF exceeds 10 MiB"},
        422: {"description": "Input is not a PDF"},
    },
)
def create_pdf_import(
    offering_id: OfferingId,
    actor: MutationActorDep,
    response: Response,
    service: Service,
    kind: Annotated[ImportKind, Form()],
    file: Annotated[UploadFile, File()],
):
    view = service.create(actor, offering_id, kind, file.filename, file.file)
    response.headers["Location"] = f"/api/v1/offerings/{offering_id}/pdf-imports/{view['jobId']}"
    return _job_response(response, view)


@router.get(
    "/{jobId}",
    operation_id="getPdfImport",
    response_model=ImportJob,
    responses={200: {"headers": {"Cache-Control": CACHE}}},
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
    responses={**ACTION_RESPONSES, 200: {"headers": {"Cache-Control": CACHE}}},
)
def retry_pdf_import(
    offering_id: OfferingId,
    job_id: JobId,
    actor: MutationActorDep,
    response: Response,
    service: Service,
):
    return _job_response(response, service.retry(actor, offering_id, job_id))


@router.post(
    "/{jobId}/group-plan",
    operation_id="planPdfImportGroups",
    response_model=ImportJob,
    responses={**ACTION_RESPONSES, 200: {"headers": {"Cache-Control": CACHE}}},
)
def plan_pdf_import_groups(
    offering_id: OfferingId,
    job_id: JobId,
    body: GroupBounds,
    actor: MutationActorDep,
    response: Response,
    service: Service,
):
    return _job_response(response, service.group_plan(actor, offering_id, job_id, body))


@router.post(
    "/{jobId}/confirm",
    operation_id="confirmPdfImport",
    status_code=201,
    response_model=ImportReceipt,
    responses=ACTION_RESPONSES,
)
def confirm_pdf_import(
    offering_id: OfferingId,
    job_id: JobId,
    body: ConfirmImport,
    actor: MutationActorDep,
    service: Service,
    response: Response,
):
    response.headers["Cache-Control"] = "private, no-store"
    return service.confirm(actor, offering_id, job_id, body)
