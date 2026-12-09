"""Read MOBI through Calibre using a disposable copy."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .epub import collect as collect_epub

MAX_INPUT_BYTES = 64 * 1024 * 1024
CONVERSION_TIMEOUT_SECONDS = 60


def collect(path):
    converter = shutil.which("ebook-convert")
    if converter is None:
        raise ValueError("MOBI evidence requires Calibre ebook-convert on PATH")
    with TemporaryDirectory(prefix="metaagent-") as directory:
        scratch = Path(directory)
        copied = scratch / "input.mobi"
        epub = scratch / "converted.epub"
        with path.open("rb") as source, copied.open("wb") as destination:
            if os.fstat(source.fileno()).st_size > MAX_INPUT_BYTES:
                raise ValueError("MOBI exceeds the 64 MiB conversion limit")
            remaining = MAX_INPUT_BYTES
            while chunk := source.read(min(remaining + 1, 1024 * 1024)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("MOBI exceeds the 64 MiB conversion limit")
                destination.write(chunk)
        with copied.open("rb") as source:
            fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
        try:
            subprocess.run(
                [converter, str(copied), str(epub)],
                cwd=scratch,
                env={
                    **os.environ,
                    "CALIBRE_CONFIG_DIRECTORY": str(scratch / "calibre-config"),
                    "QT_QPA_PLATFORM": "offscreen",
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=CONVERSION_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as error:
            raise ValueError("Calibre MOBI conversion exceeded 60 seconds") from error
        except subprocess.CalledProcessError as error:
            raise ValueError(f"Calibre MOBI conversion exited with status {error.returncode}") from error
        evidence = collect_epub(epub)
    evidence["sha256"] = fingerprint
    evidence["extraction"] = "calibre_mobi_to_epub"
    evidence["converted_metadata"] = {
        "title": evidence.pop("embedded_title"),
        "authors": evidence.pop("embedded_authors"),
    }
    return evidence
