import type { Metadata, Viewport } from "next";
import { Onest } from "next/font/google";
import "./panel.css";
import { DEMO } from "@/lib/demo";

const onest = Onest({ subsets: ["latin", "cyrillic"], variable: "--font", display: "swap" });

export const metadata: Metadata = {
  title: "Sofia",
  description: "Sofia, the banner project dispatcher",
  robots: { index: false, follow: false },
  icons: {
    icon: "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='14' fill='%23824DF1'/%3E%3Ctext x='16' y='22' font-size='17' text-anchor='middle' fill='white' font-family='Georgia,serif'%3ES%3C/text%3E%3C/svg%3E",
  },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={onest.variable} data-theme={DEMO ? "light" : undefined} style={DEMO ? { colorScheme: "light" } : undefined}>
      <body>{children}</body>
    </html>
  );
}
