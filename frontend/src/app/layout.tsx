import type { Metadata } from "next";
import "./globals.css";
import PwaRegister from "./pwa-register";
import Link from "next/link";
export const metadata: Metadata = { title: "Dialogix | Datawizable", description: "Intelligent Conversation Orchestration", manifest:"/manifest.webmanifest", icons:{icon:"/dialogix-mark.png",apple:"/dialogix-mark.png"}, themeColor:"#0B1D3D" };
export default function RootLayout({ children }: Readonly<{children: React.ReactNode}>) { return <html lang="en"><body><PwaRegister/>{children}<footer className="border-t border-slate-800 bg-[#08152c] px-5 py-6 text-center text-xs text-blue-100"><nav aria-label="Legal" className="flex flex-wrap justify-center gap-x-5 gap-y-2"><Link href="/legal/privacy">Privacy</Link><Link href="/legal/terms">Terms</Link><Link href="/legal/responsible-use">Responsible use</Link><Link href="/legal/refunds">Payments &amp; refunds</Link></nav><p className="mt-3 text-blue-200/70">© 2026 Datawizable · Dialogix</p></footer></body></html>; }
