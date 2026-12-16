import "./globals.css";
import { ToastProvider } from "@/components/Toast";

export const metadata = {
  title: "WarmUp — Email Warm-Up Platform",
  description: "Turn cold mailboxes into trusted senders. Automated Gmail warm-up with real deliverability monitoring.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <head>
        {/*
          Fonts loaded via <link> rather than next/font/google: next/font
          fetches font files from Google at BUILD time and fails the
          entire build if that network call can't complete (e.g. in a
          CI/CD environment or sandbox that restricts outbound domains).
          A <link> tag degrades gracefully instead — the build never
          depends on it, and if the request fails at runtime the CSS
          fallback stack (system sans/mono) still renders correctly.
        */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="bg-paper text-ink min-h-screen font-body">
        <ToastProvider>{children}</ToastProvider>
      </body>
    </html>
  );
}
