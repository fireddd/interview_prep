"""Extension 1 (SDE-1) — Handlers that want the body parsed into a dataclass.

A handler declares `payload: NewUser` and the framework deserialises `request.body` into that
dataclass, rejecting unknown, missing and wrongly-typed fields with 422 before the handler runs.

The point of this extension is the price: **one class, no edit to the dispatcher**. `HandlerAdapter`
is already the seam for "handlers come in shapes", and `AdapterRegistry` is already ordered by
priority, so a body-bound handler is a third adapter registered ahead of `PathParamAdapter`. If you
found yourself adding an `if` to `FrontController._dispatch`, or teaching `PathParamAdapter` about
bodies, the Adapter seam was not being used.

Two traps this file demonstrates:
  * `PathParamAdapter.supports` is a *greedy fallback* — it claims any handler without a `request`
    parameter, body-bound handlers included. Registration order is therefore load-bearing, and the
    demo asserts what the wrong order does (500, not 422).
  * `from __future__ import annotations` stringifies annotations twice over: `inspect.signature`
    needs `eval_str=True` (the solution already notes this) and `dataclasses.fields(...).type` is
    a string too, so field types come from `typing.get_type_hints`, not `field.type`.

Client contract delta: none for existing handlers. New shape added to the handler contract — a
parameter annotated with a dataclass is bound from the request body; a body that does not fit
raises `HttpError(422)`, which the existing translator already turns into a response, so the
handler never sees a malformed payload.

    python3 problems/mvc-framework/extension_1_body_model.py
"""
from __future__ import annotations

import dataclasses
import inspect
import json
from dataclasses import dataclass
from typing import Any, Callable, Mapping, get_type_hints

from solution import (
    AdapterRegistry,
    FrontController,
    HandlerAdapter,
    HttpError,
    JsonViewResolver,
    Method,
    PathParamAdapter,
    PlainTextViewResolver,
    Request,
    RequestHandlerAdapter,
    Router,
    UnsupportedHandlerError,
    ViewResolverChain,
)

_SCALARS: dict[type, tuple[type, ...]] = {
    bool: (bool,),
    int: (int,),
    float: (int, float),
    str: (str,),
}


class BodyModelAdapter(HandlerAdapter):
    """Invokes handlers with a dataclass-annotated parameter, binding it from `request.body`.

    Any remaining parameters are still path params, coerced exactly the way `PathParamAdapter`
    does, so `def replace_user(uid: int, payload: NewUser)` works: `uid` from the URL, `payload`
    from the body, one call site.
    """

    def supports(self, handler: Callable[..., Any]) -> bool:
        sig = inspect.signature(handler, eval_str=True)
        return any(dataclasses.is_dataclass(p.annotation) for p in sig.parameters.values())

    def invoke(self, handler: Callable[..., Any], request: Request) -> Any:
        sig = inspect.signature(handler, eval_str=True)
        kwargs: dict[str, Any] = {}
        for name, param in sig.parameters.items():
            if dataclasses.is_dataclass(param.annotation):
                kwargs[name] = self.bind(param.annotation, request.body)
                continue
            raw = request.params.get(name)
            if raw is None:
                if param.default is inspect.Parameter.empty:
                    raise UnsupportedHandlerError(f"missing path param {name!r}")
                continue
            kwargs[name] = param.annotation(raw) if param.annotation is int else raw
        return handler(**kwargs)

    @classmethod
    def bind(cls, model: type, body: Any) -> Any:
        """Validation is a 422, not a 500: a bad body is the client's mistake, not a framework bug.

        `HttpError` is already the "abort with a status without knowing about error formatting"
        channel, so the adapter reuses it rather than inventing a second error envelope.
        """
        if not isinstance(body, Mapping):
            raise HttpError(422, f"{model.__name__} expects a JSON object body")
        # field.type is the *string* "str" under postponed annotations; resolve properly.
        hints = get_type_hints(model)
        fields = {f.name: f for f in dataclasses.fields(model)}
        unknown = sorted(set(body) - set(fields))
        if unknown:
            raise HttpError(422, f"unknown field(s): {', '.join(unknown)}")
        kwargs: dict[str, Any] = {}
        for name, f in fields.items():
            if name not in body:
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
                    raise HttpError(422, f"missing field {name!r}")
                continue
            kwargs[name] = cls._check(name, hints[name], body[name])
        return model(**kwargs)

    @staticmethod
    def _check(name: str, expected: Any, value: Any) -> Any:
        allowed = _SCALARS.get(expected)
        if allowed is None:
            return value  # unknown annotation: pass through rather than guess
        if expected is not bool and isinstance(value, bool):
            raise HttpError(422, f"field {name!r} expects {expected.__name__}")
        if not isinstance(value, allowed):
            raise HttpError(422, f"field {name!r} expects {expected.__name__}")
        return expected(value) if expected is float else value


# ---------------------------------------------------------------------------
# Application code — this is all an app developer writes.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NewUser:
    name: str
    email: str
    admin: bool = False


def build_app(adapters: AdapterRegistry | None = None) -> tuple[FrontController, dict[int, NewUser]]:
    router = Router()
    users: dict[int, NewUser] = {1: NewUser("ada", "ada@example.com")}

    @router.route("/health")
    def health(request: Request) -> str:  # untouched shape: still claimed by RequestHandlerAdapter
        return "ok"

    @router.route("/users/<int:uid>")
    def get_user(uid: int) -> dict[str, Any]:  # untouched shape: still claimed by PathParamAdapter
        if uid not in users:
            raise HttpError(404, f"user {uid} not found")
        return {"id": uid, "name": users[uid].name}

    @router.route("/users", methods=[Method.POST])
    def create_user(payload: NewUser) -> dict[str, Any]:
        uid = max(users) + 1
        users[uid] = payload
        return {"id": uid, "name": payload.name, "admin": payload.admin}

    @router.route("/users/<int:uid>", methods=[Method.PUT])
    def replace_user(uid: int, payload: NewUser) -> dict[str, Any]:
        assert isinstance(uid, int), "path param must arrive coerced, not as a string"
        users[uid] = payload
        return {"id": uid, "email": payload.email}

    views = ViewResolverChain([JsonViewResolver(), PlainTextViewResolver()])
    # The only wiring change: one extra adapter, ahead of the greedy path-param fallback.
    adapters = adapters or AdapterRegistry(
        [RequestHandlerAdapter(), BodyModelAdapter(), PathParamAdapter()]
    )
    return FrontController(router, views, adapters=adapters), users


def main() -> None:
    app, users = build_app()

    print("== existing handler shapes are unaffected ==")
    r = app.handle(Request(Method.GET, "/health"))
    assert r.status == 200 and r.text() == "ok", r
    print(f"GET /health -> {r.status} {r.text()!r}")
    r = app.handle(Request(Method.GET, "/users/1"))
    assert json.loads(r.text()) == {"id": 1, "name": "ada"}, r.text()
    print(f"GET /users/1 -> {r.status} {r.text()}")

    print("\n== body-bound handler ==")
    r = app.handle(Request(Method.POST, "/users",
                           body={"name": "linus", "email": "l@example.com", "admin": True}))
    assert r.status == 200, r
    assert json.loads(r.text()) == {"admin": True, "id": 2, "name": "linus"}, r.text()
    assert r.content_type == "application/json", r.content_type
    assert users[2] == NewUser("linus", "l@example.com", True), users[2]
    print(f"POST /users -> {r.status} {r.text()}")

    # Path param and body model in the same signature, through the same call site.
    r = app.handle(Request(Method.PUT, "/users/1", body={"name": "ada", "email": "ada@lovelace.io"}))
    assert json.loads(r.text()) == {"email": "ada@lovelace.io", "id": 1}, r.text()
    assert users[1].admin is False, users[1]
    print(f"PUT /users/1 -> {r.status} {r.text()}")

    print("\n== validation is a 422 the handler never sees ==")
    cases = [
        ({"name": "bo"}, "missing field 'email'"),
        ({"name": "bo", "email": "b@x.io", "role": "root", "id": 9}, "unknown field(s): id, role"),
        ({"name": 7, "email": "b@x.io"}, "field 'name' expects str"),
        ({"name": "bo", "email": "b@x.io", "admin": 1}, "field 'admin' expects bool"),
        ("not-an-object", "NewUser expects a JSON object body"),
    ]
    for body, expected in cases:
        r = app.handle(Request(Method.POST, "/users", body=body))
        assert r.status == 422, (body, r.status)
        assert json.loads(r.text()) == {"error": expected}, r.text()
        print(f"POST /users {body!r:<58} -> 422 {expected}")
    assert len(users) == 2, "no rejected body reached the handler"

    print("\n== registration order is load-bearing ==")
    # PathParamAdapter claims *anything* without a `request` parameter. Put it first and it
    # swallows body-bound handlers, then fails looking for a path param named "payload".
    wrong = AdapterRegistry([RequestHandlerAdapter(), PathParamAdapter(), BodyModelAdapter()])
    app2, _ = build_app(adapters=wrong)
    r = app2.handle(Request(Method.POST, "/users", body={"name": "bo", "email": "b@x.io"}))
    assert r.status == 500, r
    assert json.loads(r.text()) == {"error": "missing path param 'payload'"}, r.text()
    print(f"wrong adapter order -> {r.status} {r.text()} (greedy fallback claimed it first)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
