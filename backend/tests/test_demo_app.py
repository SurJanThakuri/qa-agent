import httpx


def test_demo_pages_and_planted_server_bugs(demo_url: str) -> None:
    c = httpx.Client(base_url=demo_url)
    assert c.get("/").status_code in (200, 307)
    for page in ["login.html", "products.html", "product.html", "cart.html", "checkout.html", "profile.html"]:
        assert c.get("/" + page).status_code == 200, page
    assert c.post("/api/login", json={"email": "test@shop.dev", "password": "password123"}).json()["ok"]
    assert c.post("/api/coupon", json={"code": "SAVE10"}).json()["discount"] == 0.1
    assert c.post("/api/coupon", json={"code": "WELCOME"}).status_code == 500  # BUG-09
    assert c.post("/api/profile", json={"name": "Ana 🚀"}).status_code == 500  # BUG-13
    assert c.get("/terms.html").status_code == 404  # BUG-15
    assert c.get("/img/mouse-missing.png").status_code == 404  # BUG-05
    assert "reviews" not in c.get("/api/products/1").json()  # BUG-04
    assert c.post("/api/orders", json={"zip": ""}).status_code == 400  # BUG-10
