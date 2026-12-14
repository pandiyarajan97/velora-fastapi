"""IoC / Dependency Injection Container with ContextVar scopes and type-hint auto-wiring."""

from __future__ import annotations

import contextlib
import contextvars
import inspect
from typing import Any, Callable, get_type_hints


class ContextualBindingBuilder:
    def __init__(self, container: Container, concrete: Any) -> None:
        self.container = container
        self.concrete = concrete if isinstance(concrete, list) else [concrete]
        self.need: Any = None

    def needs(self, abstract: Any) -> ContextualBindingBuilder:
        self.need = abstract
        return self

    def give(self, implementation: Any) -> Container:
        for target in self.concrete:
            self.container.add_contextual_binding(target, self.need, implementation)
        return self.container


class Container:
    _instance: Container | None = None

    def __init__(self) -> None:
        self.bindings: dict[Any, dict[str, Any]] = {}
        self.instances: dict[Any, Any] = {}
        self.scoped_instances: set[Any] = set()
        self._scoped_var: contextvars.ContextVar[dict[Any, Any] | None] = contextvars.ContextVar(
            "velora_fastapi_scoped", default=None
        )
        self.aliases: dict[Any, Any] = {}
        self.abstract_aliases: dict[Any, set[Any]] = {}
        self.extenders: dict[Any, list[Callable[..., Any]]] = {}
        self.tags: dict[str, list[Any]] = {}
        self.contextual: dict[Any, dict[Any, Any]] = {}
        self.resolving_callbacks: dict[Any, list[Callable[..., Any]]] = {}
        self.build_stack: list[Any] = []

    @classmethod
    def get_instance(cls) -> Container:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def set_instance(cls, container: Container) -> Container:
        cls._instance = container
        return container

    @contextlib.contextmanager
    def scope(self, initial_store: dict[Any, Any] | None = None):
        store = dict(initial_store) if initial_store is not None else {}
        token = self._scoped_var.set(store)
        try:
            yield store
        finally:
            self._scoped_var.reset(token)

    def get_scoped_store(self) -> dict[Any, Any] | None:
        return self._scoped_var.get()

    def forget_scoped_instances(self) -> None:
        store = self.get_scoped_store()
        if store is not None:
            store.clear()
        for abstract in self.scoped_instances:
            self.instances.pop(abstract, None)

    def bind(self, abstract: Any, concrete: Any = None, shared: bool = False) -> Container:
        self.instances.pop(abstract, None)
        self.aliases.pop(abstract, None)
        self.bindings[abstract] = {"concrete": concrete if concrete is not None else abstract, "shared": shared}
        return self

    def singleton(self, abstract: Any, concrete: Any = None) -> Container:
        return self.bind(abstract, concrete, shared=True)

    def singleton_if(self, abstract: Any, concrete: Any = None) -> Container:
        if not self.bound(abstract):
            self.singleton(abstract, concrete)
        return self

    def scoped(self, abstract: Any, concrete: Any = None) -> Container:
        self.scoped_instances.add(abstract)
        return self.bind(abstract, concrete, shared=True)

    def instance(self, abstract: Any, inst: Any) -> Any:
        self.aliases.pop(abstract, None)
        self.instances[abstract] = inst
        return inst

    def alias(self, abstract: Any, alias_name: Any) -> Container:
        if alias_name == abstract:
            raise ValueError(f"[{abstract}] cannot be aliased to itself.")
        self.aliases[alias_name] = abstract
        self.abstract_aliases.setdefault(abstract, set()).add(alias_name)
        return self

    def get_alias(self, abstract: Any) -> Any:
        curr = abstract
        visited: set[Any] = set()
        while curr in self.aliases:
            if curr in visited:
                raise RuntimeError(f"Circular alias detected for [{abstract}]")
            visited.add(curr)
            curr = self.aliases[curr]
        return curr

    def when(self, concrete: Any) -> ContextualBindingBuilder:
        return ContextualBindingBuilder(self, concrete)

    def add_contextual_binding(self, concrete: Any, abstract: Any, implementation: Any) -> None:
        self.contextual.setdefault(concrete, {})[abstract] = implementation

    def get_contextual_concrete(self, abstract: Any) -> Any:
        if not self.build_stack:
            return None
        current = self.build_stack[-1]
        cmap = self.contextual.get(current, {})
        if abstract in cmap:
            return cmap[abstract]
        for al in self.abstract_aliases.get(abstract, set()):
            if al in cmap:
                return cmap[al]
        return None

    def tag(self, abstracts: Any, tags: str | list[str]) -> Container:
        tlist = tags if isinstance(tags, list) else [tags]
        alist = abstracts if isinstance(abstracts, list) else [abstracts]
        for t in tlist:
            lst = self.tags.setdefault(t, [])
            for a in alist:
                if a not in lst:
                    lst.append(a)
        return self

    def tagged(self, tag: str) -> list[Any]:
        return [self.make(a) for a in self.tags.get(tag, [])]

    def extend(self, abstract: Any, closure: Callable[[Any, Container], Any]) -> Container:
        resolved = self.get_alias(abstract)
        if resolved in self.instances:
            self.instances[resolved] = closure(self.instances[resolved], self)
        else:
            self.extenders.setdefault(resolved, []).append(closure)
        return self

    def bound(self, abstract: Any) -> bool:
        resolved = self.get_alias(abstract)
        return resolved in self.bindings or resolved in self.instances or abstract in self.aliases

    def make(self, abstract: Any, **parameters: Any) -> Any:
        resolved = self.get_alias(abstract)
        needs_ctx = self.get_contextual_concrete(resolved) is not None
        if not parameters and not needs_ctx:
            if resolved in self.scoped_instances:
                store = self.get_scoped_store()
                if store is not None and resolved in store:
                    return store[resolved]
            if resolved in self.instances:
                return self.instances[resolved]

        concrete = self.get_contextual_concrete(resolved)
        if concrete is None:
            concrete = self.bindings[resolved]["concrete"] if resolved in self.bindings else resolved

        obj = self.build(concrete, parameters) if (concrete == resolved or callable(concrete)) else self.make(concrete, **parameters)

        for ext in self.extenders.get(resolved, []):
            obj = ext(obj, self)

        is_shared = resolved in self.instances or bool(self.bindings.get(resolved, {}).get("shared"))
        if is_shared and not parameters and not needs_ctx:
            if resolved in self.scoped_instances:
                store = self.get_scoped_store()
                if store is not None:
                    store[resolved] = obj
                else:
                    self.instances[resolved] = obj
            else:
                self.instances[resolved] = obj
        return obj

    def build(self, concrete: Any, parameters: dict[str, Any] | None = None) -> Any:
        params = parameters or {}
        if not callable(concrete):
            raise TypeError(f"Target [{concrete}] is not instantiable.")
        if concrete in self.build_stack:
            chain = " -> ".join(getattr(c, "__name__", str(c)) for c in [*self.build_stack, concrete])
            raise RuntimeError(f"Circular dependency detected: {chain}")

        self.build_stack.append(concrete)
        try:
            if not inspect.isclass(concrete):
                sig = inspect.signature(concrete)
                if len(sig.parameters) == 0:
                    return concrete()
                if len(sig.parameters) == 1 and not params:
                    return concrete(self)
                return concrete(self, **params) if len(sig.parameters) >= 2 else concrete(**params)

            if hasattr(concrete, "inject") and isinstance(concrete.inject, (list, tuple)):
                deps = [params[d] if d in params else self.make(d) for d in concrete.inject]
                return concrete(*deps)

            sig = inspect.signature(concrete.__init__)
            try:
                hints = get_type_hints(concrete.__init__)
            except Exception:
                hints = {}

            kwargs: dict[str, Any] = {}
            for name, param in sig.parameters.items():
                if name == "self" or param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                    continue
                if name in params:
                    kwargs[name] = params[name]
                    continue
                if name == "app":
                    kwargs[name] = self
                    continue
                hint = hints.get(name)
                is_typing = getattr(hint, "__module__", "") == "typing"
                if hint is not None and not is_typing and (self.bound(hint) or inspect.isclass(hint)):
                    kwargs[name] = self.make(hint)
                elif self.bound(name):
                    kwargs[name] = self.make(name)
                elif param.default is not inspect.Parameter.empty:
                    continue
                else:
                    raise RuntimeError(f"Unresolvable dependency [{name}] in [{concrete.__name__}].")
            return concrete(**kwargs)
        finally:
            self.build_stack.pop()
