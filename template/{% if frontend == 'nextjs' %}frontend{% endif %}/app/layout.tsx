import type { Metadata } from "next";
import "./globals.css";

import { siteName } from "@/lib/site";

export const metadata: Metadata = {
  title: siteName,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
