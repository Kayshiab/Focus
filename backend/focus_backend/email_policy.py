"""Provider-independent approval guard. DOES NOT send emails."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, replace
from email.utils import parseaddr

class EmailApprovalError(ValueError):
    pass

def valid_address(address: str) -> bool:
    _, email = parseaddr(address)
    return email == address and "@" in email and "." in email.split("@")[-1]

def matching_contacts(query: str, contacts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    term = query.strip().casefold()
    if not term:
        return []
    return [(name, email) for name, email in contacts
            if term in name.casefold() or term in email.casefold()]

@dataclass(frozen=True)
class EmailDraft:
    recipient: str
    body: str
    revision: int = 1
    approval_digest: str | None = None

    def digest(self) -> str:
        value = f"{self.revision}\0{self.recipient}\0{self.body}"
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def revise(self, *, body: str | None = None, recipient: str | None = None) -> "EmailDraft":
        new_recipient = self.recipient if recipient is None else recipient
        if not valid_address(new_recipient):
            raise EmailApprovalError("Invalid recipient")
        return replace(self, body=self.body if body is None else body,
                       recipient=new_recipient, revision=self.revision + 1,
                       approval_digest=None)

    def approve_send(self, *, explicit_approval: bool, authenticated: bool,
                     reviewed_digest: str) -> "EmailDraft":
        if not valid_address(self.recipient) or not explicit_approval or not authenticated:
            raise EmailApprovalError("Authenticated, explicit send approval required")
        if reviewed_digest != self.digest():
            raise EmailApprovalError("Draft changed since review")
        return replace(self, approval_digest=self.digest())

    def ready_to_send(self) -> bool:
        return self.approval_digest is not None and self.approval_digest == self.digest()
