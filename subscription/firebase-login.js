import { auth } from "./firebase.js";

import {
    signInWithEmailAndPassword,
    setPersistence,
    browserLocalPersistence,
    browserSessionPersistence,
    signOut
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";


const loginForm = document.getElementById("loginForm");
const formMessage = document.getElementById("formMessage");

loginForm.addEventListener("submit", async function (event) {

    event.preventDefault();

    const email = document.getElementById("email").value.trim();
    const password = document.getElementById("password").value;
    const rememberMe = document.getElementById("rememberMe").checked;

    function showMessage(message, success = false) {
        formMessage.textContent = message;
        formMessage.style.color = success ? "#75d6a1" : "#ff7777";
    }

    try {

        await setPersistence(
            auth,
            rememberMe ? browserLocalPersistence : browserSessionPersistence
        );

        const userCredential = await signInWithEmailAndPassword(
            auth,
            email,
            password
        );

        const user = userCredential.user;

        if (!user.emailVerified) {

            await signOut(auth);

            showMessage(
                "Please verify your email before logging in. Check your inbox and spam folder."
            );

            return;
        }

        showMessage("Login successful! Redirecting...", true);

        window.location.href = "index.html";

    } catch (error) {

        let message = "Login failed. Please try again.";

        if (
            error.code === "auth/invalid-credential" ||
            error.code === "auth/wrong-password" ||
            error.code === "auth/user-not-found"
        ) {
            message = "Incorrect email or password.";
        }

        if (error.code === "auth/invalid-email") {
            message = "Please enter a valid email address.";
        }

        showMessage(message);

        console.error(error);

    }

});
