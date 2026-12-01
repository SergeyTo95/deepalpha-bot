"""Read narrowly scoped Gmail metadata and save a reviewed reply as a draft."""
import asyncio
import base64
from email.message import EmailMessage
from email.utils import getaddresses
import re
import time
from urllib.parse import quote

from desktop.figma_connector import FigmaError

BASE = "/gmail/v1/users/me/"
ID = re.compile(r"[A-Za-z0-9_-]{1,180}\Z")
MESSAGE_ID = re.compile(r"<[^<>\s\r\n]{1,250}>\Z")
FIELDS = "id,threadId,labelIds,internalDate,snippet,payload(headers)"
HEADERS = ["From", "To", "Subject", "Message-ID", "Auto-Submitted"]


def parse_message(message):
    if not isinstance(message, dict):
        raise FigmaError("secretary_source_unverified", 502)
    message_id, thread_id = message.get("id"), message.get("threadId")
    if not all(isinstance(key, str) and ID.fullmatch(key) for key in (message_id, thread_id)):
        raise FigmaError("secretary_source_unverified", 502)
    stamp, labels = str(message.get("internalDate", "")), message.get("labelIds", [])
    if not stamp.isdecimal() or len(stamp) > 15 or not isinstance(labels, list):
        raise FigmaError("secretary_source_unverified", 502)
    headers = {header["name"].lower(): header["value"] for header in message.get("payload", {}).get("headers", [])
               if isinstance(header.get("name"), str) and isinstance(header.get("value"), str)}
    return {"id": message_id, "thread_id": thread_id, "at": int(stamp), "labels": labels,
            "from": headers.get("from", ""), "to": headers.get("to", ""),
            "subject": re.sub(r"[\r\n\x00]+", " ", headers.get("subject", ""))[:300],
            "message_id": headers.get("message-id", ""), "auto_submitted": headers.get("auto-submitted", ""),
            "snippet": str(message.get("snippet") or "")[:280]}


def email_addresses(header):
    return {address.casefold() for _, address in getaddresses([header]) if address and "@" in address}


def matches(message, email, sent):
    labels = set(message["labels"])
    return ("SENT" in labels and email in email_addresses(message["to"])) if sent else (
        "INBOX" in labels and not {"SENT", "DRAFT", "SPAM", "TRASH"}.intersection(labels)
        and email in email_addresses(message["from"]))


async def message_metadata(api, connection, message_id):
    if not isinstance(message_id, str) or not ID.fullmatch(message_id):
        raise FigmaError("connection_invalid_arguments")
    raw = await api(connection, "GET", BASE + "messages/" + message_id,
                    params={"format": "metadata", "metadataHeaders": HEADERS, "fields": FIELDS})
    return parse_message(raw)


async def mailbox_address(api, connection):
    profile = await api(connection, "GET", BASE + "profile", params={"fields": "emailAddress"})
    email = profile.get("emailAddress", "")
    if not isinstance(email, str) or not email or email not in email_addresses(email):
        raise FigmaError("secretary_source_unverified", 502)
    return email.casefold()


async def read(bridge, owner, action, args):
    connection = bridge.get(owner)
    api = bridge.api_request
    if action == "find":
        result = await api(connection, "GET", BASE + "messages",
                           params={"q": args["query"], "maxResults": 8, "fields": "messages(id)"})
        rows = []
        selected = result.get("messages", [])[:8]
        for row in await asyncio.gather(*(message_metadata(api, connection, ref.get("id")) for ref in selected)):
            if matches(row, args["email"], args["sent"]):
                rows.append({key: row[key] for key in ("id", "subject", "snippet", "at")})
        return {"messages": rows}
    mailbox = await mailbox_address(api, connection)
    if action == "thread":
        if mailbox != args["mailbox"] or not ID.fullmatch(args["id"]):
            raise FigmaError("secretary_wrong_mailbox", 409)
        result = await api(connection, "GET", BASE + "threads/" + args["id"], params={
            "format": "metadata", "metadataHeaders": HEADERS, "fields": "id,messages(" + FIELDS + ")"})
        messages = [parse_message(message) for message in result.get("messages", [])]
        if result.get("id") != args["id"] or not any(
                message["id"] == args["baseline"] and "SENT" in message["labels"] for message in messages):
            raise FigmaError("secretary_source_unverified", 502)
        return messages
    if action not in {"anchor", "message"}:
        raise FigmaError("connection_invalid_arguments")
    row = await message_metadata(api, connection, args["id"])
    if not matches(row, args["email"], args["sent"]):
        raise FigmaError("secretary_source_unverified", 404)
    evidence = {"id": row["id"], "thread_id": row["thread_id"], "subject": row["subject"], "at": row["at"],
                "mailbox": mailbox,
                "url": "https://mail.google.com/mail/u/?authuser=" + quote(mailbox, safe="") + "#all/" + row["thread_id"],
                "checked_at": int(time.time())}
    if action == "message":
        full = await bridge.execute(connection, "gmail_read", {"message_id": row["id"]})
        evidence.update(text=full["text"][:9500], truncated=len(full["text"]) > 9500)
    return evidence


async def save_draft(bridge, owner, args):
    connection = bridge.get(owner)
    api = bridge.api_request
    original = await message_metadata(api, connection, args["baseline"])
    if (original["thread_id"] != args["thread_id"] or not matches(original, args["to"], True)
            or not MESSAGE_ID.fullmatch(original["message_id"])):
        raise FigmaError("secretary_source_unverified", 502)
    message = EmailMessage()
    message["To"] = args["to"]
    # Gmail uses the original subject and RFC reply headers to retain the thread.
    subject = original["subject"]
    message["Subject"] = subject if subject.lower().startswith("re:") else "Re: " + subject
    message["In-Reply-To"] = original["message_id"]
    message["References"] = original["message_id"]
    message.set_content(args["body"])
    result = await api(connection, "POST", BASE + "drafts", data={"message": {
        "threadId": args["thread_id"], "raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}})
    if result.get("message", {}).get("threadId") != args["thread_id"]:
        raise FigmaError("secretary_source_unverified", 502)
    return result.get("id")
