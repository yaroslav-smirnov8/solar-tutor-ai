# Testing Suite for InvBot

This directory contains the complete testing suite for the InvBot Telegram bot.

## Test Categories

1. **Unit Tests**: Test individual functions and classes
2. **Integration Tests**: Test interactions between components
3. **API Tests**: Test webhook endpoints and API calls
4. **End-to-End Tests**: Test complete user flows
5. **Edge Case Tests**: Test boundary conditions and error handling
6. **Mock Tests**: Test with mocked dependencies

## Test Files

- `test_user_model.py` - Unit tests for User model
- `test_subscription_logic.py` - Unit tests for subscription logic
- `test_payment_integration.py` - Unit tests for payment functions
- `test_security_validators.py` - Unit tests for security validators
- `test_database_integration.py` - Integration tests for database operations
- `test_external_api_integration.py` - Integration tests for external APIs
- `test_webhook_api.py` - API tests for webhook endpoints
- `test_e2e_user_flow.py` - End-to-end tests for user flows
- `test_edge_cases.py` - Edge case and negative tests
- `test_mocks_and_stubs.py` - Tests using mocks and stubs

## Running Tests

### Prerequisites

First, install the required testing dependencies:

```bash
pip install pytest pytest-asyncio pytest-cov
```

### Running Tests

Run all tests:
```bash
pytest
```

Run tests with coverage:
```bash
pytest --cov=.
```

Run specific test file:
```bash
pytest tests/test_user_model.py
```

Run tests with verbose output:
```bash
pytest -v
```

Run only unit tests:
```bash
pytest tests/ -k "unit"
```

Run only integration tests:
```bash
pytest tests/ -k "integration"
```

Run tests in parallel (if you have pytest-xdist):
```bash
pip install pytest-xdist
pytest -n auto
```

### Test Structure

Each test file follows the standard pytest structure:
- Fixtures for common test setup
- Descriptive test function names
- Clear assertions
- Proper documentation of what each test checks

## Test Coverage

The test suite aims to cover:
- All major functionality of the bot
- Error handling and edge cases
- Security validations
- Database operations
- External API integrations
- User interaction flows