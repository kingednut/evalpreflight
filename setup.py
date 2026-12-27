from pathlib import Path
from setuptools import setup

setup(name="evalpreflight", version="0.2.1", author="kingednut", python_requires=">=3.9",
      py_modules=["evalpreflight", "preflight_checks"], license="MIT",
      description="Check evaluation splits, submissions and Git patches offline",
      long_description=Path("README.md").read_text(encoding="utf-8"),
      long_description_content_type="text/markdown",
      url="https://github.com/kingednut/evalpreflight",
      entry_points={"console_scripts": ["evalpreflight=evalpreflight:main"]})
