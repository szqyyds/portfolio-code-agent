from setuptools import find_packages, setup


setup(
    name="portfolio-code-agent",
    version="1.1.0",
    description="A small portfolio-ready CLI code agent with tool calling, tracing, and safe workspace tools.",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    python_requires=">=3.9",
    install_requires=[],
    extras_require={"dev": ["pytest>=8.0"]},
    entry_points={"console_scripts": ["portfolio=portfolio_agent.cli:main"]},
)
