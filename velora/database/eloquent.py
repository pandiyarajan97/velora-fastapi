"""SQLAlchemy 2.0 DeclarativeBase + Laravel Eloquent Active Record ORM."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, String, event, func, inspect as sa_inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, selectinload

from ..http.exceptions import ModelNotFoundException
from ..support.utils import Collection


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class SoftDeleteMixin:
    soft_deletes: bool = True
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)


def _has_soft_deletes(cls: type) -> bool:
    return bool(getattr(cls, "soft_deletes", False)) or issubclass(cls, SoftDeleteMixin)


class EloquentQuery:
    """Fluent Laravel-style query wrapper around SQLAlchemy 2.0 Select."""

    def __init__(self, model_cls: type[Model], session: Any, include_trashed: bool = False) -> None:
        self.model_cls = model_cls
        self.session = session
        self.stmt = select(model_cls)
        if _has_soft_deletes(model_cls) and not include_trashed:
            self.stmt = self.stmt.where(model_cls.deleted_at.is_(None))

    def with_trashed(self) -> EloquentQuery:
        q = EloquentQuery(self.model_cls, self.session, include_trashed=True)
        return q

    def only_trashed(self) -> EloquentQuery:
        q = self.with_trashed()
        q.stmt = q.stmt.where(self.model_cls.deleted_at.is_not(None))
        return q

    def where(self, *args: Any, **kwargs: Any) -> EloquentQuery:
        if len(args) == 2:
            col_name, val = args
            col = getattr(self.model_cls, col_name) if isinstance(col_name, str) else col_name
            self.stmt = self.stmt.where(col == val)
        elif len(args) == 3:
            col_name, op, val = args
            col = getattr(self.model_cls, col_name) if isinstance(col_name, str) else col_name
            ops = {
                "=": col == val, "==": col == val, "!=": col != val,
                ">": col > val, ">=": col >= val, "<": col < val, "<=": col <= val,
                "like": col.like(val), "ilike": col.ilike(val),
            }
            self.stmt = self.stmt.where(ops[op.lower()])
        elif len(args) == 1:
            self.stmt = self.stmt.where(args[0])
        for k, v in kwargs.items():
            self.stmt = self.stmt.where(getattr(self.model_cls, k) == v)
        return self

    def where_in(self, col_name: str, values: list[Any]) -> EloquentQuery:
        self.stmt = self.stmt.where(getattr(self.model_cls, col_name).in_(values))
        return self

    def with_relations(self, *relations: str) -> EloquentQuery:
        for rel in relations:
            parts = rel.split(".")
            opt = selectinload(getattr(self.model_cls, parts[0]))
            curr_cls = self.model_cls
            for i, p in enumerate(parts):
                attr = getattr(curr_cls, p)
                curr_cls = attr.property.mapper.class_
                if i > 0:
                    opt = opt.selectinload(attr)
            self.stmt = self.stmt.options(opt)
        return self

    def order_by(self, col_name: str, direction: str = "asc") -> EloquentQuery:
        col = getattr(self.model_cls, col_name)
        self.stmt = self.stmt.order_by(col.desc() if direction.lower() == "desc" else col.asc())
        return self

    def latest(self, col_name: str = "created_at") -> EloquentQuery:
        return self.order_by(col_name, "desc")

    def oldest(self, col_name: str = "created_at") -> EloquentQuery:
        return self.order_by(col_name, "asc")

    def limit(self, n: int) -> EloquentQuery:
        self.stmt = self.stmt.limit(n)
        return self

    def offset(self, n: int) -> EloquentQuery:
        self.stmt = self.stmt.offset(n)
        return self

    def get(self) -> Collection:
        rows = self.session.scalars(self.stmt).all()
        return Collection(rows)

    def first(self) -> Any:
        return self.session.scalars(self.stmt.limit(1)).first()

    def first_or_fail(self) -> Model:
        obj = self.first()
        if obj is None:
            raise ModelNotFoundException(self.model_cls.__name__)
        return obj

    def count(self) -> int:
        count_stmt = select(func.count()).select_from(self.stmt.order_by(None).subquery())
        return int(self.session.scalar(count_stmt) or 0)

    def exists(self) -> bool:
        return self.first() is not None

    def paginate(self, per_page: int = 15, page: int = 1) -> dict[str, Any]:
        curr = max(1, int(page or 1))
        total = self.count()
        items = self.offset((curr - 1) * per_page).limit(per_page).get()
        last_page = max(1, math.ceil(total / per_page))
        return {
            "data": items,
            "meta": {
                "current_page": curr,
                "per_page": per_page,
                "total": total,
                "last_page": last_page,
                "from": None if total == 0 else (curr - 1) * per_page + 1,
                "to": None if total == 0 else min(curr * per_page, total),
            },
        }

    def __getattr__(self, name: str) -> Any:
        scope_fn = getattr(self.model_cls, f"scope_{name}", None)
        if callable(scope_fn):
            def caller(*args: Any, **kwargs: Any) -> EloquentQuery:
                scope_fn(self, *args, **kwargs)
                return self
            return caller
        raise AttributeError(f"'{type(self).__name__}' has no attribute '{name}'")


class Model(Base):
    """Abstract SQLAlchemy 2.0 Active Record Model with Laravel Eloquent ergonomics."""

    __abstract__ = True
    _connection_resolver: Any = None
    _model_registry: dict[str, type[Model]] = {}
    _factory: Any = None

    primary_key: str = "id"
    fillable: list[str] = []
    hidden: list[str] = []
    soft_deletes: bool = False

    @classmethod
    def set_connection_resolver(cls, db: Any) -> None:
        Model._connection_resolver = db

    @classmethod
    def session(cls) -> Any:
        if Model._connection_resolver is None:
            raise RuntimeError("DatabaseManager resolver not set on Model.")
        return Model._connection_resolver.session()

    @classmethod
    def register_model(cls) -> None:
        Model._model_registry[cls.__name__] = cls

    @classmethod
    def resolve_model(cls, name: str) -> type[Model] | None:
        return Model._model_registry.get(name)

    @classmethod
    def query(cls) -> EloquentQuery:
        return EloquentQuery(cls, cls.session())

    @classmethod
    def all(cls) -> Collection: return cls.query().get()
    @classmethod
    def find(cls, ident: Any) -> Any: return cls.query().where(cls.primary_key, int(ident) if str(ident).isdigit() else ident).first()

    @classmethod
    def find_or_fail(cls, ident: Any) -> Model:
        obj = cls.find(ident)
        if obj is None:
            raise ModelNotFoundException(cls.__name__, [ident])
        return obj

    @classmethod
    def where(cls, *args: Any, **kwargs: Any) -> EloquentQuery: return cls.query().where(*args, **kwargs)
    @classmethod
    def first_where(cls, *args: Any, **kwargs: Any) -> Any: return cls.query().where(*args, **kwargs).first()
    @classmethod
    def with_relations(cls, *rels: str) -> EloquentQuery: return cls.query().with_relations(*rels)
    @classmethod
    def with_trashed(cls) -> EloquentQuery: return cls.query().with_trashed()
    @classmethod
    def count(cls) -> int: return cls.query().count()
    @classmethod
    def paginate(cls, per_page: int = 15, page: int = 1) -> dict[str, Any]: return cls.query().paginate(per_page, page)

    @classmethod
    def create(cls, attributes: dict[str, Any] | None = None, **kwargs: Any) -> Model:
        data = {**(attributes or {}), **kwargs}
        if cls.fillable:
            data = {k: v for k, v in data.items() if k in cls.fillable}
        inst = cls(**data)
        inst.save()
        return inst

    @classmethod
    def observe(cls, observer: dict[str, Any] | Any) -> None:
        hook_map = {
            "creating": "before_insert",
            "created": "after_insert",
            "updating": "before_update",
            "updated": "after_update",
            "deleting": "before_delete",
            "deleted": "after_delete",
        }
        for l_evt, sa_evt in hook_map.items():
            fn = observer.get(l_evt) if isinstance(observer, dict) else getattr(observer, l_evt, None)
            if callable(fn):
                event.listen(cls, sa_evt, lambda _m, _c, target, cb=fn: cb(target))

    @classmethod
    def factory(cls, count: int | None = None) -> Any:
        if cls._factory is None:
            raise RuntimeError(f"No factory defined for [{cls.__name__}].")
        f = cls._factory.clone()
        return f.count(count) if count is not None else f

    def get_route_key(self) -> Any:
        return getattr(self, self.__class__.primary_key)

    def fill(self, attributes: dict[str, Any]) -> Model:
        for k, v in attributes.items():
            if not self.__class__.fillable or k in self.__class__.fillable:
                setattr(self, k, v)
        return self

    def save(self) -> Model:
        sess = self.__class__.session()
        sess.add(self)
        sess.commit()
        sess.refresh(self)
        return self

    def update(self, attributes: dict[str, Any] | None = None, **kwargs: Any) -> Model:
        self.fill({**(attributes or {}), **kwargs})
        return self.save()

    def delete(self) -> bool:
        sess = self.__class__.session()
        if _has_soft_deletes(self.__class__):
            self.deleted_at = datetime.now(timezone.utc)
            sess.add(self)
            sess.commit()
        else:
            sess.delete(self)
            sess.commit()
        return True

    def force_delete(self) -> bool:
        sess = self.__class__.session()
        sess.delete(self)
        sess.commit()
        return True

    def restore(self) -> bool:
        if not _has_soft_deletes(self.__class__):
            return False
        self.deleted_at = None
        self.save()
        return True

    def is_dirty(self) -> bool:
        return self.__class__.session().is_modified(self)

    def relation_loaded(self, name: str) -> bool:
        insp = sa_inspect(self)
        return name not in insp.unloaded and hasattr(self, name)

    def get_relation(self, name: str) -> Any:
        return getattr(self, name, None)

    def to_dict(self) -> dict[str, Any]:
        hidden = set(self.__class__.hidden)
        mapper = sa_inspect(self.__class__)
        out: dict[str, Any] = {}
        for col in mapper.column_attrs:
            if col.key in hidden:
                continue
            val = getattr(self, col.key)
            out[col.key] = val.isoformat() if isinstance(val, datetime) else val
        insp = sa_inspect(self)
        for rel in mapper.relationships:
            if rel.key in hidden or rel.key in insp.unloaded:
                continue
            rval = getattr(self, rel.key)
            if rval is None:
                out[rel.key] = None
            elif isinstance(rval, list):
                out[rel.key] = [x.to_dict() if hasattr(x, "to_dict") else x for x in rval]
            elif hasattr(rval, "to_dict"):
                out[rel.key] = rval.to_dict()
        return out
