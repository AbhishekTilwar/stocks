import { initializeApp } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js";
import { getAnalytics } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-analytics.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-firestore.js";
import { getStorage } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-storage.js";

export const firebaseConfig = {
  apiKey: "AIzaSyAwM8jzejfLsJ1r1HmeaBNq8fc7zzFti4I",
  authDomain: "stocks-fd0ca.firebaseapp.com",
  projectId: "stocks-fd0ca",
  storageBucket: "stocks-fd0ca.firebasestorage.app",
  messagingSenderId: "542158991748",
  appId: "1:542158991748:web:be5739b29cef63a41e2dd1",
  measurementId: "G-WLVTLWCY9L",
};

export const app = initializeApp(firebaseConfig);
export const db = getFirestore(app);
export const storage = getStorage(app);

export let analytics = null;
if (typeof window !== "undefined") {
  analytics = getAnalytics(app);
}
