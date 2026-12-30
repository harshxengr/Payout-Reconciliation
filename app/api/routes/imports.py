import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.ingestion.exceptions import CSVValidationError
from app.services.import_service import import_transactions

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB

UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB

MAX_FILENAME_LENGTH = 255

router = APIRouter(
    prefix="/payouts",
    tags=["imports"],
)


class ImportResponse(BaseModel):
    import_id: int
    version: int
    row_count: int
    reused: bool


@router.post(
    "/{payout_id}/imports",
    response_model=ImportResponse,
)
def create_import(
    payout_id: int,
    source: Literal["books", "provider"] = Form(...),
    file: UploadFile = File(...),
):
    filename = (file.filename or "upload.csv").replace("\\", "/")
    safe_filename = Path(filename).name

    if safe_filename in {"", ".", ".."}:
        safe_filename = "upload.csv"

    if len(safe_filename) > MAX_FILENAME_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=(f"Filename must be {MAX_FILENAME_LENGTH} characters or fewer"),
        )

    try:
        with tempfile.TemporaryDirectory(prefix="payout-import-") as temp_dir:
            file_path = Path(temp_dir) / safe_filename

            with file_path.open("wb") as destination:
                total_bytes = 0

                while chunk := file.file.read(UPLOAD_CHUNK_SIZE):
                    total_bytes += len(chunk)

                    if total_bytes > MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Uploaded file exceeds the maximum allowed size of 10 MiB",
                        )

                    destination.write(chunk)

            result = import_transactions(
                payout_id=payout_id,
                source=source,
                file_path=file_path,
            )

        return {
            "import_id": result.import_id,
            "version": result.version,
            "row_count": result.row_count,
            "reused": result.reused,
        }

    except CSVValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "row_number": exc.row_number,
                "message": exc.message,
            },
        ) from exc

    except ValueError as exc:
        if str(exc) == "Payout not found":
            raise HTTPException(
                status_code=404,
                detail="Payout not found",
            ) from exc

        if str(exc) == "Import is not completed":
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    finally:
        file.file.close()
