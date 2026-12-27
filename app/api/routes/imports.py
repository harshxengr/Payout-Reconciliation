import shutil
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.ingestion.exceptions import CSVValidationError
from app.services.import_service import import_transactions

router = APIRouter(
    prefix="/payouts",
    tags=["imports"],
)


@router.post("/{payout_id}/imports")
def create_import(
    payout_id: int,
    source: Literal["books", "provider"] = Form(...),
    file: UploadFile = File(...),
):
    filename = (file.filename or "upload.csv").replace("\\", "/")
    safe_filename = Path(filename).name

    if safe_filename in {"", ".", ".."}:
        safe_filename = "upload.csv"

    try:
        with tempfile.TemporaryDirectory(prefix="payout-import-") as temp_dir:
            file_path = Path(temp_dir) / safe_filename

            with file_path.open("wb") as destination:
                shutil.copyfileobj(file.file, destination)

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
