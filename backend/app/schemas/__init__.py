"""Marshmallow schema base definitions for API payload validation."""

from marshmallow import Schema, fields


class BaseSchema(Schema):
    """Shared base schema configuration."""

    class Meta:
        ordered = True


class HealthResponseSchema(BaseSchema):
    """Schema describing the /api/v1/health response."""

    status = fields.String(required=True)
    service = fields.String(required=True)
    db_dialect = fields.String(required=True)
    min_mysql_version = fields.String(required=True)
