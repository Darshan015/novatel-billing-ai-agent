from contextlib import contextmanager
from uuid import uuid4

import pytest

from app import authorization as authz


@pytest.fixture
def runtime(monkeypatch):
    subject = uuid4()
    monkeypatch.setattr(authz, "verify_token", lambda _: subject)

    class Runtime:
        role = "customer"
        active = True
        visible = ()
        audit = None
        in_transaction = False
        bound_subject = None
        result = None

        @contextmanager
        def begin(self):
            self.in_transaction = True
            try:
                yield self
            finally:
                self.bound_subject = None
                self.in_transaction = False

        def execute(self, statement, params):
            assert self.in_transaction
            if statement is authz._SET_SUBJECT:
                assert params == {"subject": str(subject)}
                self.bound_subject = subject
            elif statement is authz._LOOKUP_IDENTITY:
                assert params == {"subject": self.bound_subject}
                self.result = self.role if self.active else None
            elif statement is authz._VISIBLE_ACCOUNT:
                self.result = 1 if params["account_id"] in self.visible else None
            elif statement is authz._AUDIT:
                assert params["subject"] == self.bound_subject
                self.audit = params["outcome"], params["reason"]
            else:
                raise AssertionError("Unexpected SQL")
            return self

        def scalar_one_or_none(self):
            return self.result

    return Runtime()


@pytest.mark.parametrize(
    ("role", "visible", "account", "allowed"),
    [
        ("customer", ("ACC90001", "ACC90002"), "ACC90001", True),
        ("customer", ("ACC90001", "ACC90002"), "ACC90002", True),
        ("customer", ("ACC90001", "ACC90002"), "ACC90003", False),
        ("customer", ("ACC90003", "ACC90005"), "ACC90003", True),
        ("customer", ("ACC90003", "ACC90005"), "ACC90005", True),
        ("customer", ("ACC90003", "ACC90005"), "ACC90001", False),
        ("support_agent", ("ACC90001",), "ACC90001", True),
        ("support_agent", ("ACC90001",), "ACC90003", False),
        ("supervisor", ("ACC90003",), "ACC90003", True),
        ("admin", ("ACC90003",), "ACC90003", True),
        ("finance_approver", ("ACC90003",), "ACC90003", False),
        (None, (), "ACC90001", False),
        ("unknown_role", (), "ACC90001", False),
    ],
)
def test_account_gate(runtime, role, visible, account, allowed):
    runtime.role, runtime.visible = role, visible
    if allowed:
        with authz.authorized_read(runtime, "mock-token", "balance:read", account_id=account) as conn:
            assert conn is runtime and conn.in_transaction and conn.bound_subject
        assert runtime.audit == ("SUCCESS", None)
    else:
        with pytest.raises(authz.AuthorizationDenied, match="^Access denied$"):
            with authz.authorized_read(runtime, "mock-token", "balance:read", account_id=account):
                pytest.fail("Unauthorized request reached query")
        assert runtime.audit == ("DENIED", "ACCESS_DENIED")
    assert runtime.bound_subject is None


def test_inactive_identity(runtime):
    runtime.active = False
    runtime.visible = ("ACC90001",)
    with pytest.raises(authz.AuthorizationDenied, match="^Access denied$"):
        with authz.authorized_read(runtime, "mock-token", "balance:read", account_id="ACC90001"):
            pytest.fail("Inactive identity reached query")
    assert runtime.audit == ("DENIED", "ACCESS_DENIED")


@pytest.mark.parametrize("role", ["support_agent", "supervisor", "admin", "finance_approver"])
def test_employee_sop_permission(runtime, role):
    runtime.role = role
    with authz.authorized_read(runtime, "mock-token", "internal_sop:read"):
        pass


@pytest.mark.parametrize("permission", ["internal_sop:read", "refund:write", "unknown"])
def test_customer_disallowed_permissions(runtime, permission):
    with pytest.raises(authz.AuthorizationDenied, match="^Access denied$"):
        with authz.authorized_read(runtime, "mock-token", permission):
            pytest.fail("Unauthorized request reached query")


def test_hidden_account_and_missing_resource_return_same_denial(runtime):
    runtime.visible = ("ACC90001",)
    for account in ("ACC90001", "ACC90003", "ACC_MISSING"):
        with pytest.raises(authz.AuthorizationDenied, match="^Access denied$"):
            with authz.authorized_read(runtime, "mock-token", "invoice:read", account_id=account):
                assert account == "ACC90001"
                raise authz.AuthorizationDenied
        assert runtime.audit == ("DENIED", "ACCESS_DENIED")
