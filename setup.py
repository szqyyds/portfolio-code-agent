from setuptools import find_packages, setup


setup(
    name="portfolio-code-agent",
    version="2.0.0",
    description="A safe, auditable local coding agent with plan approval, test-driven repair, tracing, and evaluation.",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    python_requires=">=3.9",
    install_requires=[],
    extras_require={"dev": ["pytest>=8.0"]},
    entry_points={"console_scripts": ["portfolio=portfolio_agent.cli:main"]},
)
