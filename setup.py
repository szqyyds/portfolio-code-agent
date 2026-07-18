from setuptools import find_packages, setup


setup(
    name="nuc-router-lab",
    version="0.1.0",
    description="A reproducible research product for tool-use routing.",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    python_requires=">=3.9",
    install_requires=[],
    extras_require={"dev": ["pytest>=8.0"]},
    entry_points={"console_scripts": ["nuc-router=nuc_router.cli:main"]},
)
