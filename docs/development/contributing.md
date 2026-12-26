# Contributing

Test-driven development flow, coding conventions, and pull requests.

## Test-driven development

### Development flow

```bash
# 1. Write tests for new feature (tests/test_*.py)
# 2. Verify test fails
pytest tests/test_your_module.py::test_new_feature -v

# 3. Implement feature
# 4. Verify test passes
pytest tests/test_your_module.py::test_new_feature -v

# 5. Run all unit tests
pytest tests/ -v

# 6. Add integration tests if needed
pytest tests/ -m integration -v
```

For test-writing guidelines (unit vs integration examples), mock
infrastructure, and execution strategy, see [Testing](testing.md).

---

## Coding conventions

### Python style

```python
# Follow PEP 8
# Indentation: 4 spaces
# Line length: 99 characters max (see [tool.ruff] in pyproject.toml)

# Class names: PascalCase
class WebPageRequests:
    pass


# Function/variable names: snake_case
def download_file(url, file_name):
    file_path = Path(file_name)
    ...


# Constants: UPPER_CASE
DEFAULT_TIMEOUT = 10
MAX_RETRIES = 3
```

### Docstrings

```python
def download_file(url: str, directory: Path) -> Path:
    """Download a file from the specified URL.

    Args:
        url: Download source URL
        directory: Destination directory

    Returns:
        Path to the downloaded file

    Raises:
        WebFileError: When download fails
    """
    ...
```

---

## Pull request workflow

1. **Create or check Issue**
2. **Create branch**
   ```bash
   git checkout -b feature/your-feature
   ```

3. **Development**
   - Write code
   - Write tests
   - Run unit tests

4. **Commit**
   ```bash
   pytest tests/ -v
   git add -A
   git commit -m "Add your feature"
   ```

5. **Push**
   ```bash
   git push origin feature/your-feature
   ```

6. **Create Pull Request**
   - Create PR on GitHub
   - CI/CD runs unit tests
   - Wait for review

7. **After Merge**
   - Integration tests are opt-in (`pytest -m integration`) and are not
     run in CI; run them locally when the change touches browser or
     network code.

---

## References

### External documentation

- [pytest](https://docs.pytest.org/)
- [requests](https://requests.readthedocs.io/)
- [lxml](https://lxml.de/)
- [Selenium](https://selenium-python.readthedocs.io/)
- [Playwright](https://playwright.dev/python/)
- [ffmpy](https://github.com/Ch00k/ffmpy)

### Project documentation

- [Architecture](architecture.md) - Module responsibilities and design decisions
- [Testing](testing.md) - Testing strategy and commands
- [Setup](setup.md) - Development environment and tooling
- [Release](release.md) - Versioning and release procedure
- [Specifications](../spec/README.md) - Behavioral contracts and APIs
- [Operations](../operations/README.md) - Selenium, Playwright, console, Docker,
  and Kubernetes
