import logging
import re
from typing import Optional

log = logging.getLogger(__name__)

_cache: dict[str, str] = {}
_store = None
_contacts_available: Optional[bool] = None


def _request_access(store) -> bool:
    """Trigger the macOS Contacts permission dialog and pump the run loop until answered."""
    import time
    import Contacts
    import CoreFoundation

    granted_box: list[Optional[bool]] = [None]

    def handler(granted, error):
        granted_box[0] = bool(granted)

    store.requestAccessForEntityType_completionHandler_(
        Contacts.CNEntityTypeContacts, handler
    )

    deadline = time.time() + 30
    while granted_box[0] is None and time.time() < deadline:
        CoreFoundation.CFRunLoopRunInMode(
            CoreFoundation.kCFRunLoopDefaultMode, 0.1, False
        )

    return granted_box[0] is True


def _get_store():
    global _store, _contacts_available
    if _contacts_available is False:
        return None
    if _store is not None:
        return _store
    try:
        import Contacts
        store = Contacts.CNContactStore.alloc().init()

        status = Contacts.CNContactStore.authorizationStatusForEntityType_(
            Contacts.CNEntityTypeContacts
        )
        # 0 = notDetermined, 3 = authorized
        if status == 0:
            granted = _request_access(store)
            if not granted:
                log.warning("Contacts permission denied — falling back to AddressBook SQLite")
                _contacts_available = False
                return None
        elif status != 3:
            log.warning("Contacts access restricted/denied (status=%s) — falling back", status)
            _contacts_available = False
            return None

        _store = store
        _contacts_available = True
        return _store
    except Exception as exc:
        log.warning("Contacts framework unavailable: %s — falling back to AddressBook SQLite", exc)
        _contacts_available = False
        return None


def normalize_phone(phone: str) -> str:
    """Strip all non-digit characters; remove leading country code 1 for NANP numbers."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def _name_from_contact(contact) -> str:
    given = contact.givenName() or ""
    family = contact.familyName() or ""
    full = f"{given} {family}".strip()
    return full if full else ""


def _lookup_phone(store, phone: str) -> Optional[str]:
    try:
        import Contacts
        keys = [
            Contacts.CNContactGivenNameKey,
            Contacts.CNContactFamilyNameKey,
            Contacts.CNContactPhoneNumbersKey,
        ]
        normalized = normalize_phone(phone)
        # Try the normalized 10-digit form first, then the original string.
        for candidate in [normalized, phone]:
            cn_number = Contacts.CNPhoneNumber.phoneNumberWithStringValue_(candidate)
            predicate = Contacts.CNContact.predicateForContactsMatchingPhoneNumber_(cn_number)
            result = store.unifiedContactsMatchingPredicate_keysToFetch_error_(
                predicate, keys, None
            )
            contacts = result[0] if isinstance(result, (list, tuple)) else result
            if contacts:
                name = _name_from_contact(contacts[0])
                if name:
                    return name

        # CNContact predicate may miss non-standard stored formats; do a manual scan
        # of all contacts and compare normalized digits.
        fetch_request = Contacts.CNContactFetchRequest.alloc().initWithKeysToFetch_(keys)
        found: list = []

        def handler(contact, stop):
            for ph in contact.phoneNumbers():
                stored = normalize_phone(ph.value().stringValue())
                if stored == normalized:
                    found.append(contact)
                    stop[0] = True
                    return

        store.enumerateContactsWithFetchRequest_error_usingBlock_(fetch_request, None, handler)
        if found:
            name = _name_from_contact(found[0])
            if name:
                return name

        return None
    except Exception as exc:
        log.debug("CNContact phone lookup failed: %s", exc)
        return None


def _lookup_email(store, email: str) -> Optional[str]:
    try:
        import Contacts
        keys = [
            Contacts.CNContactGivenNameKey,
            Contacts.CNContactFamilyNameKey,
            Contacts.CNContactEmailAddressesKey,
        ]
        predicate = Contacts.CNContact.predicateForContactsMatchingEmailAddress_(email)
        result = store.unifiedContactsMatchingPredicate_keysToFetch_error_(
            predicate, keys, None
        )
        contacts = result[0] if isinstance(result, (list, tuple)) else result
        if contacts:
            name = _name_from_contact(contacts[0])
            if name:
                return name
        return None
    except Exception:
        return None


def _lookup_addressbook_sqlite(phone: str) -> Optional[str]:
    """Fallback: scan AddressBook SQLite databases when CNContact is unavailable."""
    import glob
    import sqlite3
    import os

    normalized = normalize_phone(phone)
    base = os.path.expanduser("~/Library/Application Support/AddressBook/Sources")
    dbs = glob.glob(os.path.join(base, "*", "AddressBook-v22.abcddb"))
    for db_path in dbs:
        try:
            con = sqlite3.connect(db_path, timeout=2)
            cur = con.cursor()
            cur.execute("""
                SELECT r.ZFIRSTNAME, r.ZLASTNAME, p.ZFULLNUMBER
                FROM ZABCDPHONENUMBER p
                JOIN ZABCDRECORD r ON p.ZOWNER = r.Z_PK
                WHERE p.ZFULLNUMBER IS NOT NULL
            """)
            for first, last, stored_num in cur.fetchall():
                if normalize_phone(stored_num or "") == normalized:
                    name = f"{first or ''} {last or ''}".strip()
                    if name:
                        con.close()
                        return name
            con.close()
        except Exception as exc:
            log.debug("AddressBook SQLite scan failed for %s: %s", db_path, exc)
    return None


def _pretty_phone(phone: str) -> str:
    """Format +14452057717 → +1 (445) 205-7717, or return as-is if unrecognized."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        return f"+1 ({digits[1:4]}) {digits[4:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return phone


def lookup_name(identifier: str) -> str:
    """Resolve a phone number or email to a display name. Falls back to formatted number."""
    if identifier in _cache:
        return _cache[identifier]

    store = _get_store()
    name: Optional[str] = None
    is_email = "@" in identifier

    if store is not None:
        name = _lookup_email(store, identifier) if is_email else _lookup_phone(store, identifier)

    if name is None and not is_email:
        name = _lookup_addressbook_sqlite(identifier)

    if name is None:
        name = identifier if is_email else _pretty_phone(identifier)

    _cache[identifier] = name
    return name


def clear_cache() -> None:
    _cache.clear()
