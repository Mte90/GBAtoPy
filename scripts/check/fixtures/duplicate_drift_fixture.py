# Fixture for testing runtime_duplicates.py negative case
# This file contains a NEW duplicated function name that should make the check FAIL

class FakeModule1:
    def new_untracked_function(self):
        """This function is duplicated below and should be caught."""
        pass

class FakeModule2:
    def new_untracked_function(self):
        """Duplicate of above - should trigger FAIL."""
        pass
