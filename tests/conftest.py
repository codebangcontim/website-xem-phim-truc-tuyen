"""Mọi test chạy trên CSDL SQLite tạm, không đụng `cinematch.db` thật."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="cinematch_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["JWT_SECRET_KEY"] = "test_secret_0123456789abcdef0123456789abcdef"
# Không gọi mô hình ngôn ngữ thật khi chạy test
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["ADMIN_USERNAME"] = "quan_tri"
os.environ["ADMIN_PASSWORD"] = "mat_khau_quan_tri"
os.environ["ADMIN_SECRET_KEY"] = "khoa_phien_quan_tri_0123456789abcdef"
