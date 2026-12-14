/**
 * Branding configuration.
 *
 * The logo is the official Federation University logo published on https://www.federation.edu.au
 * (contentassets/.../federation-uni_logo_blue-2024_rgb.svg). Colours and typefaces were taken from the public
 * website stylesheet. Before any production use, confirm usage with the University's Marketing & Brand team and
 * replace with assets from the approved brand portal if they differ.
 */
export const brand = {
  name: "Federation University",
  appName: "Academic Integrity AI Assistant",
  logo: "/brand/federation-university-logo.svg",
  website: "https://www.federation.edu.au",
  assetSource: "federation.edu.au public website (2024 logo)",
  assetsRequireVerification: true,
  disclaimer:
    "Prototype decision-support tool. Not an official or endorsed Federation University system.",
  colours: {
    navy: "#041243",
    blue: "#22397e",
    royal: "#0602ff",
    purple: "#7d127a",
    mint: "#69dfa1",
    mintDark: "#0ac46b",
    grey: "#413e3d",
    orange: "#f29912",
  },
} as const;

export const AI_REPORT_DISCLAIMER =
  "This report is an AI-generated decision-support document. It does not establish that academic misconduct has " +
  "occurred. All findings require appropriate human review under Federation University's applicable policies and " +
  "procedures.";
