import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "mini-ecu-platform · build metrics",
  description: "Bazel build time, test results and cache hit trends",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
