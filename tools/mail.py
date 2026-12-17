"""Classic Outlook uses the current Windows profile. No passwords in JARVIS."""

import json
import re
from dataclasses import dataclass
from typing import Protocol
from config.settings import ROOT
from tools.registry import Refused


class ContactResolver:
    def __init__(self, path=ROOT / "data/settings/contacts.json"):
        self.path = path

    def resolve(self, name):
        if re.fullmatch(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", name):
            return name
        entries = json.loads(self.path.read_text("utf8")) if self.path.exists() else []
        matches = [
            e
            for e in entries
            if name.casefold() in e["name"].casefold().split()
            or name.casefold() == e["name"].casefold()
        ]
        if not matches:
            raise Refused(
                f"I need a verified address for {name}. Use the full email address."
            )
        if len(matches) > 1:
            raise Refused(
                "Which contact? Use the full address. "
                + " · ".join(e["name"] for e in matches)
            )
        address = matches[0]["email"]
        if not re.fullmatch(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", address):
            raise Refused("Invalid contact address.")
        return address


@dataclass(frozen=True)
class Draft:
    recipient: str
    subject: str
    body: str
    attachment: object = None

    def preview(self):
        return f"To: {self.recipient}\nSubject: {self.subject}\n{self.body}\nAttachment: {self.attachment or 'None'}"


class EmailProvider(Protocol):
    def send(self, draft: Draft) -> str: ...
    def inbox(self, query: str) -> str: ...


class CalendarProvider(Protocol):
    def events(self, start, end): ...
    def create(self, event): ...
    def reschedule(self, event_id, when): ...
    def cancel(self, event_id): ...


class Outlook:
    def invoke(self, operation):
        import pythoncom
        from win32com.client import Dispatch

        pythoncom.CoInitialize()
        try:
            return operation(Dispatch("Outlook.Application"))
        except Exception as exc:
            raise Refused(
                "Classic Outlook couldn't verify the operation. Check your account and Outbox before retrying."
            ) from exc
        finally:
            pythoncom.CoUninitialize()

    def send(self, draft):
        def submit(app):
            msg = app.CreateItem(0)
            msg.To = draft.recipient
            msg.Subject = draft.subject
            msg.Body = draft.body
            if draft.attachment:
                msg.Attachments.Add(str(draft.attachment))
            if not msg.Recipients.ResolveAll() or msg.Recipients.Count != 1:
                raise Refused("Recipient verification failed.")
            msg.Send()
            return "Outlook accepted the message for sending. Delivery is unverified."

        return self.invoke(submit)

    def inbox(self, query):
        def read(app):
            items = app.GetNamespace("MAPI").GetDefaultFolder(6).Items
            items.Sort("[ReceivedTime]", True)
            found = []
            for i in range(1, min(items.Count, 100) + 1):
                item = items.Item(i)
                if item.Class != 43:
                    continue
                title = f"{item.SenderName} · {item.Subject}"
                if query.lower() in title.lower():
                    found.append(title)
                if len(found) == 5:
                    break
            return "\n".join(found) or "No match in the latest 100 messages."

        return self.invoke(read)
