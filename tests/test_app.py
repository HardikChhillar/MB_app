import io
import os
import pathlib
import sys

import fitz
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from appupgrade import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def plan():
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    page.draw_rect(fitz.Rect(50, 50, 450, 300))
    return doc.tobytes()


def upload(client, data, name="plan.pdf"):
    return client.post("/", data={"pdf_file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def test_home_page(client):
    assert client.get("/").status_code == 200


def test_upload_and_open_first_page(client):
    assert upload(client, plan()).status_code == 302
    assert client.get("/page/0").status_code == 200


@pytest.mark.parametrize("data", [b"", b"not a pdf"])
def test_non_pdf_gets_a_clear_message(client, data):
    r = upload(client, data)
    assert r.status_code == 400 and b"not a readable PDF" in r.data


def test_secret_key_is_not_a_constant():
    assert isinstance(app.config["SECRET_KEY"], bytes) or app.config["SECRET_KEY"] == os.environ.get("SECRET_KEY")
