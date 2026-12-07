
import { auth, db } from "./firebase.js";

import {
    createUserWithEmailAndPassword,
    updateProfile,
    sendEmailVerification
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";

import {
    doc,
    setDoc,
    serverTimestamp
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";


const registerForm = document.getElementById("registerForm");

registerForm.addEventListener("submit", async function (event) {

    event.preventDefault();

    const name = document.getElementById("fullName").value.trim();
    const email = document.getElementById("email").value.trim();
    const password = document.getElementById("password").value;
    const confirmPassword = document.getElementById("confirmPassword").value;

    const errorMessage = document.getElementById("errorMessage");

    function showMessage(message, success = false) {
        errorMessage.innerText = message;
        errorMessage.style.display = "block";
        errorMessage.style.color = success ? "#75d6a1" : "#ff7777";
    }

    if (name.length < 2) {
        showMessage("Please enter your full name.");
        return;
    }

    if (password.length < 8) {
        showMessage("Password must contain at least 8 characters.");
        return;
    }

    if (password !== confirmPassword) {
        showMessage("Passwords do not match.");
        return;
    }

    try {

        const userCredential = await createUserWithEmailAndPassword(
            auth,
            email,
            password
        );

        const user = userCredential.user;

        await updateProfile(user, {
            displayName: name
        });

        await setDoc(doc(db, "users", user.uid), {
            name: name,
            email: email,
            createdAt: serverTimestamp()
        });

        await sendEmailVerification(user);

        showMessage(
            "Account created successfully! Please verify your email.",
            true
        );

        registerForm.reset();

    } catch (error) {

        console.error(error);

        let message = "Registration failed. Please try again.";

        if (error.code === "auth/email-already-in-use") {
            message = "This email is already registered.";
        } else if (error.code === "auth/invalid-email") {
            message = "Please enter a valid email address.";
        } else if (error.code === "auth/weak-password") {
            message = "Please choose a stronger password.";
        } else if (error.code === "permission-denied") {
            message = "Firestore permission denied. Check your security rules.";
        }

        showMessage(message);

    }

});