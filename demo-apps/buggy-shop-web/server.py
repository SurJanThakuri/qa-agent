"""Buggy Shop — a deliberately buggy web shop used as the QA Agent benchmark.

Run:  uv run --project backend python demo-apps/buggy-shop-web/server.py [--port 8765]

Every planted bug is documented in PLANTED_BUGS.md. Do NOT fix them.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).parent
STATIC = ROOT / "static"

PRODUCTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "name": "Classic Tee",
        "price": 19.0,
        "image": "/img/tee.svg",
        "reviews": [{"stars": 5}],
    },
    {
        "id": 2,
        "name": "Canvas Backpack",
        "price": 49.0,
        "image": "/img/backpack.svg",
        "reviews": [],
    },
    # BUG-05: image file does not exist -> broken image
    {
        "id": 3,
        "name": "Wireless Mouse",
        "price": 25.0,
        "image": "/img/mouse-missing.png",
        "reviews": [],
    },
    # BUG-02: absurdly long name overflows its card
    {
        "id": 4,
        "name": "Ultra-Premium Extra-Comfortable Ergonomic Mechanical Keyboard With RGBBacklightAndDetachableCable",
        "price": 129.0,
        "image": "/img/keyboard.svg",
        "reviews": [],
    },
    {
        "id": 5,
        "name": "Ceramic Mug",
        "price": 12.0,
        "image": "/img/mug.svg",
        "reviews": [{"stars": 4}],
    },
]

COUPONS = {"SAVE10": 0.10}


def _crash(exc: Exception) -> JSONResponse:
    """Simulate an unhandled server exception (logged, generic 500 to the client)."""
    print(f"[buggy-shop] unhandled {type(exc).__name__}: {exc}")
    return JSONResponse({"error": "Internal Server Error"}, status_code=500)


def create_app(slow_seconds: float = 8.0) -> FastAPI:
    app = FastAPI(title="Buggy Shop", docs_url=None, redoc_url=None)
    app.state.orders = []
    app.state.profile = {"name": "Test User", "email": "test@shop.dev", "phone": ""}

    @app.get("/")
    async def root() -> RedirectResponse:
        return RedirectResponse("/login.html")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login")
    async def login(body: dict[str, Any]) -> JSONResponse:
        email = str(body.get("email", ""))
        password = str(body.get("password", ""))
        if email == "test@shop.dev" and password == "password123":
            return JSONResponse(
                {"ok": True, "user": {"email": email, "name": "Test User"}}
            )
        return JSONResponse(
            {"ok": False, "error": "Invalid email or password"}, status_code=401
        )

    @app.get("/api/products")
    async def products() -> list[dict[str, Any]]:
        # BUG-04 support: product 2 intentionally has no "reviews" key in the list payload
        out = []
        for p in PRODUCTS:
            item = {k: v for k, v in p.items() if k != "reviews"}
            out.append(item)
        return out

    @app.get("/api/products/{pid}")
    async def product(pid: int) -> JSONResponse:
        for p in PRODUCTS:
            if p["id"] == pid:
                data = dict(p)
                # BUG-04: payload omits `reviews`, the page code reads reviews.length -> TypeError
                data.pop("reviews", None)
                return JSONResponse(data)
        return JSONResponse({"error": "not found"}, status_code=404)

    @app.get("/api/recommendations")
    async def recommendations() -> list[dict[str, Any]]:
        # BUG-03: very slow endpoint -> spinner stays for many seconds
        await asyncio.sleep(slow_seconds)
        return PRODUCTS[:2]

    @app.post("/api/coupon")
    async def coupon(body: dict[str, Any]) -> JSONResponse:
        code = str(body.get("code", "")).strip()
        if code == "WELCOME":
            # BUG-09: server crashes for this coupon
            return _crash(RuntimeError("coupon table lookup failed"))
        if code.upper() in COUPONS:
            return JSONResponse({"ok": True, "discount": COUPONS[code.upper()]})
        return JSONResponse({"ok": False, "error": "Coupon not found"}, status_code=404)

    @app.post("/api/orders")
    async def orders(request: Request) -> JSONResponse:
        body = await request.json()
        if not str(body.get("zip", "")).strip():
            return JSONResponse({"error": "zip required"}, status_code=400)
        order = {"id": len(app.state.orders) + 1, **body}
        app.state.orders.append(order)
        return JSONResponse({"order": {"id": order["id"]}})

    @app.get("/api/profile")
    async def get_profile() -> dict[str, Any]:
        return dict(app.state.profile)

    @app.post("/api/profile")
    async def save_profile(body: dict[str, Any]) -> JSONResponse:
        name = str(body.get("name", ""))
        # BUG-13: non-ASCII (emoji) names crash the server
        try:
            name.encode("ascii")
        except UnicodeEncodeError as exc:
            return _crash(exc)
        app.state.profile.update(
            {
                "name": name,
                "email": body.get("email", ""),
                "phone": body.get("phone", ""),
            }
        )
        return JSONResponse({"ok": True})

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
