from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base


class Generation(Base):
    __tablename__ = 'generations'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=datetime.utcnow)
    generation_type = Column(String(50), nullable=True)
    language = Column(String(20), nullable=True)
    content_length = Column(Integer, nullable=True)
    parameters = Column(Text, nullable=True)

    user = relationship("User", back_populates="generations")


class Image(Base):
    __tablename__ = 'images'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=datetime.utcnow)
    prompt = Column(Text, nullable=True)
    language = Column(String(20), nullable=True)
    image_url = Column(String(500), nullable=True)

    user = relationship("User", back_populates="images")


class ScheduledMessage(Base):
    __tablename__ = 'scheduled_messages'

    id = Column(Integer, primary_key=True)
    message_text = Column(Text)
    message_photo_path = Column(String(255))
    message_photo_caption = Column(Text)
    scheduled_at = Column(DateTime)
    is_sent = Column(Boolean, default=False)

    def __repr__(self):
        return f"<ScheduledMessage(id={self.id}, scheduled_at={self.scheduled_at}, is_sent={self.is_sent})>"
