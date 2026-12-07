// =========================================================
// VECTORRAG SUBSCRIPTION WEBSITE
// FIREBASE CONNECTED JAVASCRIPT
// =========================================================

import { auth, db } from "./firebase.js";

import {
    onAuthStateChanged,
    signOut
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";

import {
    doc,
    getDoc
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";


// =========================================================
// ELEMENTS
// =========================================================

const profileBtn = document.getElementById("profileBtn");
const profileDropdown = document.getElementById("profileDropdown");

const profileName = document.getElementById("profileName");
const currentPlan = document.getElementById("currentPlan");

const profileAvatar = document.getElementById("profileAvatar");
const dropdownAvatar = document.getElementById("dropdownAvatar");

const dropdownName = document.getElementById("dropdownName");
const dropdownEmail = document.getElementById("dropdownEmail");

const logoutBtn = document.getElementById("logoutBtn");

const planButtons = document.querySelectorAll(".plan-button");

const planModal = document.getElementById("planModal");
const closeModal = document.getElementById("closeModal");
const cancelBtn = document.getElementById("cancelBtn");

const modalTitle = document.getElementById("modalTitle");
const modalDescription = document.getElementById("modalDescription");
const continueBtn = document.getElementById("continueBtn");


// =========================================================
// CURRENT USER
// =========================================================

let user = null;
let selectedPlan = null;


// =========================================================
// AVATAR
// =========================================================

function updateAvatar(element, name, photoURL) {

    if (!element) return;

    if (photoURL) {

        element.textContent = "";
        element.style.backgroundImage = `url("${photoURL}")`;
        element.style.backgroundSize = "cover";
        element.style.backgroundPosition = "center";

    } else {

        element.style.backgroundImage = "none";
        element.textContent = name.charAt(0).toUpperCase();

    }

}


// =========================================================
// PROFILE INFORMATION
// =========================================================

async function updateProfile(firebaseUser) {

    user = firebaseUser;

    if (firebaseUser) {

        let name = firebaseUser.displayName || "User";

        try {

            const userRef = doc(db, "users", firebaseUser.uid);
            const userSnapshot = await getDoc(userRef);

            if (userSnapshot.exists()) {
                name = userSnapshot.data().name || name;
            }

        } catch (error) {

            console.error("Profile loading error:", error);

        }

        const email = firebaseUser.email || "";
        const photoURL = firebaseUser.photoURL;

        profileName.textContent = name;
        dropdownName.textContent = name;
        dropdownEmail.textContent = email;

        updateAvatar(profileAvatar, name, photoURL);
        updateAvatar(dropdownAvatar, name, photoURL);

        // Display-only plan status
        currentPlan.textContent = "Free Plan";

        document.querySelectorAll(
            '.profile-dropdown a[href="login.html"], .profile-dropdown a[href="register.html"]'
        ).forEach(link => {
            link.style.display = "none";
        });

        const profileLink = document.querySelector(
            '.profile-dropdown a[href="profile.html"]'
        );

        if (profileLink) {
            profileLink.style.display = "block";
        }

        logoutBtn.style.display = "block";

    } else {

        profileName.textContent = "Guest User";
        dropdownName.textContent = "Guest User";
        dropdownEmail.textContent = "Not signed in";

        updateAvatar(profileAvatar, "Guest", null);
        updateAvatar(dropdownAvatar, "Guest", null);

        currentPlan.textContent = "Free Plan";

        document.querySelectorAll(
            '.profile-dropdown a[href="login.html"], .profile-dropdown a[href="register.html"]'
        ).forEach(link => {
            link.style.display = "block";
        });

        const profileLink = document.querySelector(
            '.profile-dropdown a[href="profile.html"]'
        );

        if (profileLink) {
            profileLink.style.display = "none";
        }

        logoutBtn.style.display = "none";

    }

}


// =========================================================
// FIREBASE AUTHENTICATION LISTENER
// =========================================================

onAuthStateChanged(auth, (firebaseUser) => {

    updateProfile(firebaseUser);

});


// =========================================================
// PROFILE DROPDOWN
// =========================================================

profileBtn.addEventListener("click", function (event) {

    event.stopPropagation();
    profileDropdown.classList.toggle("show");

});

document.addEventListener("click", function (event) {

    if (
        !profileBtn.contains(event.target) &&
        !profileDropdown.contains(event.target)
    ) {

        profileDropdown.classList.remove("show");

    }

});


// =========================================================
// FIREBASE LOGOUT
// =========================================================

logoutBtn.addEventListener("click", async function () {

    try {

        await signOut(auth);

        profileDropdown.classList.remove("show");

        alert("You have been signed out successfully.");

        window.location.href = "login.html";

    } catch (error) {

        console.error("Logout error:", error);

        alert("Unable to sign out. Please try again.");

    }

});


// =========================================================
// PLAN SELECTION
// =========================================================

function openPlanModal(plan) {

    selectedPlan = plan;

    planModal.classList.add("active");

    if (plan === "Free") {

        modalTitle.textContent = "VectorRAG Free";

        modalDescription.textContent =
            "Explore the Free plan and its available features.";

        continueBtn.textContent = "Got It";

    }

    else if (plan === "Pro") {

        modalTitle.textContent = "VectorRAG Pro";

        modalDescription.textContent =
            "Subscribe to VectorRAG Pro for ₹299. Continue to secure checkout.";

        continueBtn.textContent = "Continue to Checkout";

    }

    else if (plan === "Plus") {

        modalTitle.textContent = "VectorRAG Plus";

        modalDescription.textContent =
            "Subscribe to VectorRAG Plus for ₹999. Continue to secure checkout.";

        continueBtn.textContent = "Continue to Checkout";

    }

}


// =========================================================
// PLAN BUTTON EVENTS
// =========================================================

planButtons.forEach(function (button) {

    button.addEventListener("click", function () {

        openPlanModal(button.dataset.plan);

    });

});


// =========================================================
// CLOSE MODAL
// =========================================================

function closePlanModal() {

    planModal.classList.remove("active");
    selectedPlan = null;

}

closeModal.addEventListener("click", closePlanModal);

cancelBtn.addEventListener("click", closePlanModal);

planModal.addEventListener("click", function (event) {

    if (event.target === planModal) {
        closePlanModal();
    }

});

document.addEventListener("keydown", function (event) {

    if (event.key === "Escape") {

        closePlanModal();
        profileDropdown.classList.remove("show");

    }

});


// =========================================================
// CONTINUE BUTTON - PAYMENT CHECKOUT
// =========================================================

continueBtn.addEventListener("click", function () {

    if (!selectedPlan) return;

    const plan = selectedPlan;

    closePlanModal();

    // Free plan remains informational

    if (plan === "Free") {
        return;
    }

    // Check Firebase login

    const currentUser = auth.currentUser || user;

    if (!currentUser) {

        alert("Please sign in before purchasing a subscription.");

        window.location.href = "login.html";

        return;

    }

    // Check email verification

    if (!currentUser.emailVerified) {

        alert("Please verify your email address before purchasing.");

        return;

    }

    // Navigate to checkout

    window.location.href =
        `checkout.html?plan=${encodeURIComponent(plan)}`;

});


// =========================================================
// INITIALIZATION
// =========================================================

console.log("VectorRAG Firebase Subscription Website Loaded!");

// ==========================================
// FREE PLAN - OPEN VECTORRAG EXTENSION
// ==========================================

const freePlanBtn = document.getElementById("freePlanBtn");

if (freePlanBtn) {

    freePlanBtn.addEventListener("click", async () => {

        const EXTENSION_ID = "YOUR_EXTENSION_ID";

        try {

            // Open extension
            const extensionURL =
                `chrome-extension://${EXTENSION_ID}/sidepanel.html`;

            window.open(extensionURL, "_blank");

            // Close subscription page
            setTimeout(() => {
                window.close();
            }, 1000);

        } catch (error) {

            console.error("Extension opening failed:", error);

            alert("Please open VectorRAG from your Chrome extensions.");

        }

    });

}