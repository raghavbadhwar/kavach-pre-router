import type { Metadata } from "next";
import { GeistMono } from "geist/font/mono";
import { GeistSerifRegular } from "geist/font/serif/regular";
import "./style.css";

export const metadata: Metadata = { title: "ClearVault · Dossier Workbench", description: "Privacy-first AI workbench for evidence-linked document review." };

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" className={[GeistMono.variable, GeistSerifRegular.variable].join(" ")}><body>{children}</body></html>;
}
