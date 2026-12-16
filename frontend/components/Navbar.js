"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { clearTokens } from "@/lib/api";

const links = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/mailboxes", label: "Mailboxes" },
  { href: "/templates", label: "Templates" },
  { href: "/pricing", label: "Plan" },
];

export default function Navbar() {
  const pathname = usePathname();
  const router = useRouter();

  function logout() {
    clearTokens();
    router.push("/login");
  }

  return (
    <nav className="bg-white border-b border-ink/[0.06]">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 flex items-center justify-between h-16">
        <div className="flex items-center gap-8">
          <Link href="/dashboard" className="font-display font-semibold text-ink">WarmUp</Link>
          <div className="hidden sm:flex items-center gap-6">
            {links.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                className={`text-sm font-medium transition-colors ${
                  pathname === l.href ? "text-ember-600" : "text-slate-450 hover:text-ink"
                }`}
              >
                {l.label}
              </Link>
            ))}
          </div>
        </div>
        <button onClick={logout} className="text-sm text-slate-450 hover:text-ink transition-colors">
          Log out
        </button>
      </div>
    </nav>
  );
}
