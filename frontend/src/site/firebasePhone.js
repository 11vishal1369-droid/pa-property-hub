import { initializeApp, getApps } from "firebase/app";
import { getAuth, RecaptchaVerifier, signInWithPhoneNumber, signOut } from "firebase/auth";

const config = {
  apiKey: process.env.REACT_APP_FIREBASE_API_KEY,
  authDomain: process.env.REACT_APP_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.REACT_APP_FIREBASE_PROJECT_ID,
  appId: process.env.REACT_APP_FIREBASE_APP_ID,
};

const auth = () => getAuth(getApps()[0] || initializeApp(config));
let verifier = null;

export async function sendOtp(mobile10, buttonId) {
  const a = auth();
  if (verifier) { verifier.clear(); verifier = null; }
  verifier = new RecaptchaVerifier(a, buttonId, { size: "invisible" });
  return signInWithPhoneNumber(a, `+91${mobile10}`, verifier);
}

export async function confirmOtp(confirmation, code) {
  const cred = await confirmation.confirm(code);
  const token = await cred.user.getIdToken(true);
  await signOut(auth());
  return token;
}

export const otpError = (e) => ({
  "auth/invalid-phone-number": "That mobile number isn't valid.",
  "auth/too-many-requests": "Too many attempts. Please wait a while and try again.",
  "auth/invalid-verification-code": "The OTP is incorrect. Please check and try again.",
  "auth/code-expired": "The OTP has expired. Please request a new one.",
  "auth/unauthorized-domain": "OTP verification isn't enabled for this website yet. Please contact support.",
  "auth/captcha-check-failed": "Security check failed. Please reload the page and try again.",
  "auth/quota-exceeded": "SMS limit reached for today. Please try again later.",
}[e?.code] || e?.message || "Something went wrong. Please try again.");
