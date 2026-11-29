import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin", "latin-ext"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
	title: "Global Connect — Her görüşmeye prova edilmiş satış zekâsı",
	description: "Dijital ikizlerle prova yapan, canlı görüşme sinyalleriyle stratejisini uyarlayan AI satış uzmanı agent.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="tr" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
		<body className="min-h-full bg-[#fbfaf6] text-[#171912] font-sans">{children}</body>
    </html>
  );
}
