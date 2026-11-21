import Link from "next/link";
import type {ReactNode} from "react";

export function LegalPage({title,summary,children}:{title:string;summary:string;children:ReactNode}){
  return <main className="min-h-screen bg-[#f5f7fb] px-5 py-10 text-[#10213f] md:py-16"><article className="mx-auto max-w-4xl rounded-3xl border border-slate-200 bg-white p-6 shadow-sm md:p-10"><Link href="/" className="text-sm font-semibold text-[#d51e35]">← Back to Dialogix</Link><p className="mt-8 text-xs font-semibold uppercase tracking-[.2em] text-[#d51e35]">Dialogix by Datawizable</p><h1 className="mt-3 text-4xl font-semibold">{title}</h1><p className="mt-4 text-lg text-slate-600">{summary}</p><p className="mt-3 text-sm text-slate-500">Effective: 19 November 2026 · Version 1.0</p><div className="legal-copy mt-10 space-y-8">{children}</div><div className="mt-10 rounded-2xl bg-slate-50 p-5 text-sm text-slate-600">Questions or formal requests: <a className="font-semibold text-[#d51e35] underline" href="mailto:privacy@datawizable.com">privacy@datawizable.com</a></div></article></main>
}

export function Section({title,children}:{title:string;children:ReactNode}){return <section><h2 className="text-xl font-semibold">{title}</h2><div className="mt-3 space-y-3 leading-7 text-slate-600">{children}</div></section>}
