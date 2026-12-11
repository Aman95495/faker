from faker import Faker
import pytest

def test_pyfloat_returns_negative_with_bounds():
    f = Faker()
    Faker.seed(0)
    
    # Generate 100 floats
    results = [f.pyfloat(min_value=-1, max_value=1) for _ in range(100)]
    
    # Check that at least some are negative
    assert any(x < 0 for x in results), f"Expected at least one negative value, but got {results}"
    
    # Check that at least some are positive
    assert any(x > 0 for x in results), f"Expected at least one positive value, but got {results}"
