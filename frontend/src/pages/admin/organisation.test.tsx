import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { api } from "../../api";

vi.mock("../../auth", () => ({ useAuth: () => ({ user: { id: 1 } }) }));

import { UsersAdmin } from "./organisation";

/**
 * Setting another account's password is the administrator's only (the server
 * refuses anyone else), and an SSO account gets a local password only once the
 * administrator confirmed it in the row.
 */

const SSO_USER = { id: 2, email: "bob@example.com", display_name: "Bob", role: "member", tribe_id: 1,
  is_break_glass: false, auth_subject: "sso|bob", status: "active" };

function renderUsers(role: string) {
  localStorage.setItem("trt_lang", "fr");
  vi.spyOn(api, "get").mockImplementation(((url: string) =>
    Promise.resolve(url === "/api/admin/users" ? [SSO_USER]
      : url === "/api/tribes" ? [{ id: 1, name: "T1" }]
      : url === "/api/admin/personas" ? { personas: [] } : [])) as never);
  const put = vi.spyOn(api, "put").mockResolvedValue({} as never);
  const perms = { role, tribe_id: 1, can_access_admin: true, admin_tabs: ["users"],
    assignable_roles: ["member"], can_create_tribe: false, can_manage_users: true };
  render(<I18nProvider><UsersAdmin perms={perms as never} /></I18nProvider>);
  return put;
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("UsersAdmin password", () => {
  it("is not offered to a tribe leader for someone else", async () => {
    renderUsers("tribe_leader");
    await screen.findByDisplayValue("Bob");
    expect(screen.queryByRole("button", { name: "Mot de passe" })).toBeNull();
  });

  it("asks an admin to confirm a local password on an SSO account, then says so to the server", async () => {
    const put = renderUsers("admin");
    fireEvent.click(await screen.findByRole("button", { name: "Mot de passe" }));
    expect(screen.getByText(/Ce compte se connecte par SSO/)).toBeDefined();
    fireEvent.change(screen.getByLabelText(/Mot de passe.*Bob/), { target: { value: "S3cret-pass!" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter le mot de passe local" }));
    await waitFor(() => expect(put).toHaveBeenCalled());
    expect(put.mock.calls[0][1]).toEqual({ password: "S3cret-pass!", allow_local_password: true });
  });
});
