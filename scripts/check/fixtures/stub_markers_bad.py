# Stub marker negative-test fixture
# Each marker class that stub_metric.py should detect

def empty_function():
    pass

def another_empty():
    pass

def returns_none_placeholder():
    return None

def returns_zero_placeholder():
    return 0

def not_implemented_yet():
    raise NotImplementedError

def with_todo():
    # TODO: implement this
    return 0

def with_fixme():
    # FIXME: fix this later
    return 0

def print_only():
    print("debug")

# Legitimate uses (should NOT be counted as stubs):
def legitimate_except_pass():
    try:
        do_something()
    except ValueError:
        pass  # deliberate no-op

def legitimate_return_zero_arithmetic():
    return 0 + 5  # arithmetic context

def legitimate_return_none_tuple():
    return None, 0  # tuple return
