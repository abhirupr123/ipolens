"""Versioned output template. The bundled file is the default.

A row in `output_templates` with the same code and version replaces the file,
so a team can change labels without a release. The render stores the version
it used.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

_PATH = Path(__file__).resolve().parent / "templates" / "ipo_working.json"


@dataclass(frozen=True, slots=True)
class OutputTemplateDef:
    code: str
    version: str
    name: str
    description: str
    document: dict

    def label(self, key: str, default: str = "") -> str:
        labels = self.document.get("labels")
        if isinstance(labels, dict) and isinstance(labels.get(key), str):
            return str(labels[key])
        return default

    def sheets(self) -> list[str]:
        raw = self.document.get("sheets")
        if not isinstance(raw, list) or not raw:
            raise ValueError("output template has no sheets")
        return [str(item) for item in raw]

    def sections(self) -> list[dict]:
        raw = self.document.get("sections")
        if not isinstance(raw, list) or not raw:
            raise ValueError("output template has no sections")
        return [item for item in raw if isinstance(item, dict)]

    def issue_label(self, issue_type: str) -> str:
        return self.label(f"issue_type_{issue_type}", issue_type)


def load_output_template() -> OutputTemplateDef:
    payload = json.loads(_PATH.read_text())
    return template_from_document(payload)


def template_from_document(payload: dict) -> OutputTemplateDef:
    code = str(payload.get("code") or "")
    version = str(payload.get("version") or "")
    if not code or not version:
        raise ValueError("output template needs a code and a version")
    if not payload.get("sheets") or not payload.get("sections"):
        raise ValueError("output template needs sheets and sections")
    return OutputTemplateDef(
        code=code,
        version=version,
        name=str(payload.get("name") or code),
        description=str(payload.get("description") or ""),
        document=payload,
    )


def resolve_output_template(
    session: Session, code: str | None = None, version: str | None = None
) -> OutputTemplateDef:
    bundled = load_output_template()
    wanted_code = code or bundled.code
    wanted_version = version or bundled.version
    from ipolens.models import OutputTemplate

    row = session.scalar(
        select(OutputTemplate).where(
            OutputTemplate.code == wanted_code,
            OutputTemplate.version == wanted_version,
        )
    )
    if row is not None:
        return template_from_document(row.document)
    if wanted_code == bundled.code and wanted_version == bundled.version:
        return bundled
    raise ValueError(f"unknown output template {wanted_code}@{wanted_version}")
