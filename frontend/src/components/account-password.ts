export const PASSWORD_HINT =
  "At least 10 characters, including three of: lowercase letters, uppercase letters, digits and symbols.";

/** Mirrors the server-side password strength rule; returns an error message or null. */
export function passwordProblem(password: string): string | null {
  if (password.length < 10) return "Password must be at least 10 characters.";
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(password)).length;
  if (classes < 3) return "Password must contain at least three of: lowercase, uppercase, digits, symbols.";
  return null;
}
