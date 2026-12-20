import { redirect } from "next/navigation";
import AuthForm from "./AuthForm";
import "./auth.css";

export default function AuthPage() { redirect("/login"); }
