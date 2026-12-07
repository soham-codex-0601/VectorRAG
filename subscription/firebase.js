import { initializeApp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";
import { getAuth } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";

const firebaseConfig = {
    apiKey: "AIzaSyBpdjqDT7N2t3JSTLrsLKuzELABzQUEZr8",
    authDomain: "vectorrag-893e8.firebaseapp.com",
    projectId: "vectorrag-893e8",
    storageBucket: "vectorrag-893e8.firebasestorage.app",
    messagingSenderId: "330403075081",
    appId: "1:330403075081:web:5ae7693ce29a6751c194d8"
};

const app = initializeApp(firebaseConfig);

export const auth = getAuth(app);
export const db = getFirestore(app);