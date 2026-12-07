
import { auth, db } from "./firebase.js";

import {
    onAuthStateChanged,
    updateProfile,
    signOut
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";

import {
    doc,
    getDoc,
    setDoc,
    updateDoc
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";


const profileImage = document.getElementById("profileImage");
const displayName = document.getElementById("displayName");
const fullName = document.getElementById("fullName");
const email = document.getElementById("email");
const currentPlan = document.getElementById("currentPlan");
const saveProfile = document.getElementById("saveProfile");
const logoutBtn = document.getElementById("logoutBtn");
const profileMessage = document.getElementById("profileMessage");

let currentUser = null;


// LOAD USER PROFILE

onAuthStateChanged(auth, async (user) => {

    if (!user) {
        window.location.href = "login.html";
        return;
    }

    currentUser = user;

    const userRef = doc(db, "users", user.uid);

    try {

        const userSnapshot = await getDoc(userRef);

        let name = user.displayName || "User";

        if (userSnapshot.exists()) {
            name = userSnapshot.data().name || name;
        }

        fullName.value = name;
        displayName.textContent = name;

        email.value = user.email || "";

        profileImage.src = user.photoURL ||
            `https://ui-avatars.com/api/?name=${encodeURIComponent(name)}&background=7542aa&color=fff`;

        currentPlan.value =
            localStorage.getItem("vectorRAGPlan") || "Free Plan";

    } catch (error) {

        console.error(error);
        profileMessage.textContent = "Unable to load profile.";

    }

});


// SAVE PROFILE

saveProfile.addEventListener("click", async () => {

    if (!currentUser) return;

    const name = fullName.value.trim();

    if (name.length < 2) {
        profileMessage.textContent = "Please enter a valid name.";
        return;
    }

    try {

        saveProfile.disabled = true;

        await updateProfile(currentUser, {
            displayName: name
        });

        const userRef = doc(db, "users", currentUser.uid);
        const userSnapshot = await getDoc(userRef);

        if (userSnapshot.exists()) {

            await updateDoc(userRef, {
                name: name
            });

        } else {

            await setDoc(userRef, {
                name: name,
                email: currentUser.email,
                createdAt: new Date()
            });

        }

        displayName.textContent = name;

        profileMessage.style.color = "#75d6a1";
        profileMessage.textContent = "Profile updated successfully!";

    } catch (error) {

        console.error(error);

        profileMessage.style.color = "#ff7777";
        profileMessage.textContent = "Unable to update profile.";

    } finally {

        saveProfile.disabled = false;

    }

});


// SIGN OUT

logoutBtn.addEventListener("click", async () => {

    try {

        await signOut(auth);

        localStorage.removeItem("vectorRAGUser");

        window.location.href = "login.html";

    } catch (error) {

        console.error(error);
        profileMessage.textContent = "Sign out failed.";

    }

});
