import datetime
import uuid

from sqlalchemy import Column, DateTime, UnicodeText
from sqlalchemy.dialects.postgresql import JSONB

from ckan import model
from ckan.plugins import toolkit as tk


def now():
    """Naive UTC, like the rest of CKAN's timestamps."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class FreshFileSource(tk.BaseModel):
    """The private origin of an uploaded resource.

    Lives in its own table on purpose: anything stored on the resource itself
    is public through ``resource_show``.
    """
    __tablename__ = "freshfiles_source"

    resource_id = Column(UnicodeText, primary_key=True)
    source_url = Column(UnicodeText, nullable=False)
    # private request headers (tokens, API keys), as {name: value}
    headers = Column(JSONB)
    frequency = Column(UnicodeText, nullable=False)
    # id of the editor who configured it: file updates are recorded as theirs
    user_id = Column(UnicodeText)
    # Outcome of the latest check, copied from its FreshFileCheck row:
    # None (never checked) | updated | unchanged | error
    latest_status = Column(UnicodeText)
    latest_error = Column(UnicodeText)
    content_hash = Column(UnicodeText)
    last_checked = Column(DateTime)
    last_changed = Column(DateTime)
    next_check = Column(DateTime)
    created = Column(DateTime, nullable=False, default=now)
    modified = Column(DateTime, nullable=False, default=now, onupdate=now)

    @classmethod
    def get(cls, resource_id):
        return model.Session.get(cls, resource_id)


class FreshFileCheck(tk.BaseModel):
    """One check of a source: the history behind ``latest_status``."""
    __tablename__ = "freshfiles_check"

    id = Column(UnicodeText, primary_key=True, default=lambda: str(uuid.uuid4()))
    resource_id = Column(UnicodeText, nullable=False, index=True)
    checked_at = Column(DateTime, nullable=False, default=now)
    # updated | unchanged | error
    status = Column(UnicodeText, nullable=False)
    error = Column(UnicodeText)

    @classmethod
    def latest(cls, resource_id, limit=None):
        """Checks of a resource, newest first."""
        query = model.Session.query(cls).filter(cls.resource_id == resource_id).order_by(cls.checked_at.desc())
        return query.limit(limit).all() if limit else query.all()


def forget(resource_id, session=None):
    """Delete the source of a resource and its history. Does not commit."""
    session = session or model.Session
    session.query(FreshFileCheck).filter(FreshFileCheck.resource_id == resource_id).delete()
    session.query(FreshFileSource).filter(FreshFileSource.resource_id == resource_id).delete()
