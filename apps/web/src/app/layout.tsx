import "@fontsource-variable/orbitron";
import "@fontsource-variable/space-grotesk";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import "./globals.css";

export const metadata = {
  title: "zdWiki v1 — Engineering Memory & Console",
  description: "High-performance Local-first Engineering Knowledge Operating System with Version-Aware Memory & Verified Loops.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className="dark"
      suppressHydrationWarning
    >
      <body className="min-h-screen bg-canvas text-textMain antialiased font-sans selection:bg-brass selection:text-canvas">
        {children}
      </body>
    </html>
  );
}
