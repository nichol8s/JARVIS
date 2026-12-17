"""Exercise the installed PDF parser and local model against a disposable fixture."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QGuiApplication, QPdfWriter, QPainter
from tools.documents import DocumentManager
from config.settings import load
from providers.ollama import Ollama

app = QGuiApplication([])
settings = load()
llm = Ollama(settings.host, settings.model)
with TemporaryDirectory() as folder:
    root = Path(folder)
    doc = root / "report.pdf"
    writer = QPdfWriter(str(doc))
    painter = QPainter(writer)
    painter.drawText(200, 500, "The solar forecasting project finished on Tuesday.")
    writer.newPage()
    painter.drawText(
        200, 500, "Machine learning reduced prediction errors by twelve percent."
    )
    painter.end()
    del painter, writer
    manager = DocumentManager([root])
    result = manager.answer(
        doc, "Where does this document mention machine learning?", llm, Event()
    )
    print(result, flush=True)
    assert "page 2" in result
    summary = manager.answer(doc, "summary", llm, Event())
    print(summary, flush=True)
    assert "solar" in summary.lower()
