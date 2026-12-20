import "./globals.css";

export const metadata = {
  title: "Supply Chain Risk Analyst",
  description: "Monitor disruption risk before it becomes expensive.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
