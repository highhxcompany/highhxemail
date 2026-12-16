from __future__ import annotations

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class EmailTemplate(Base, UUIDPkMixin, TimestampMixin):
    """
    A single template 'part'. Full emails are assembled at send-time by
    app.services.template_engine, which combines a subject fragment +
    greeting + body opener + question + closing + signoff — each drawn
    from these rows — plus per-slot synonym substitution. With 5 category
    pools of ~40-60 rows each, the combinatorial space is in the millions,
    but we materialize 1000+ rows here (category-labelled) as the seed
    corpus requested.
    """
    __tablename__ = "email_templates"

    category: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    # category in: subject, greeting, opener, question, closing, signoff
    body: Mapped[str] = mapped_column(Text, nullable=False)  # may contain {{placeholders}}
    tone: Mapped[str] = mapped_column(String(32), default="neutral")  # neutral/casual/formal
    language: Mapped[str] = mapped_column(String(8), default="en")
    is_active: Mapped[bool] = mapped_column(default=True)
