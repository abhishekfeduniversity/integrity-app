import type { Metadata } from "next";
import { Inter, Sora } from "next/font/google";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

// Inter (body) and Sora (headings) are the typefaces used on federation.edu.au.
const inter = Inter({ variable: "--font-sans", subsets: ["latin"] });
const sora = Sora({ variable: "--font-sora", subsets: ["latin"] });

export const metadata: Metadata = {
  title: {
    default: "Academic Integrity AI Assistant · Federation University",
    template: "%s · Academic Integrity AI Assistant",
  },
  description:
    "Decision-support tool for Federation University staff managing potential academic integrity concerns.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-AU" className={`${inter.variable} ${sora.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <TooltipProvider>{children}</TooltipProvider>
        <Toaster theme="light" richColors position="top-right" />
      </body>
    </html>
  );
}
