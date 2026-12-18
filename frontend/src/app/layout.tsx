import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Agent Payments Tracker · Stellar",
  description: "Live index of x402 and MPP agent payments on Stellar testnet and mainnet.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full font-sans">{children}</body>
    </html>
  );
}
