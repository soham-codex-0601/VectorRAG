/* =========================================================
   VECTORRAG AUTHENTICATION
   Login Page Functionality
========================================================= */

document.addEventListener("DOMContentLoaded", () => {

    // ELEMENTS
    const loginForm = document.getElementById("loginForm");
    const passwordInput = document.getElementById("password");
    const togglePassword = document.getElementById("togglePassword");
    const message = document.getElementById("formMessage");
    const forgotPassword = document.getElementById("forgotPassword");

    // PASSWORD VISIBILITY TOGGLE
    if (togglePassword && passwordInput) {

        togglePassword.addEventListener("click", () => {

            const isPassword = passwordInput.type === "password";

            passwordInput.type = isPassword ? "text" : "password";

            togglePassword.textContent = isPassword ? "Hide" : "Show";

        });

    }


    // LOGIN FORM VALIDATION
    if (loginForm) {

        loginForm.addEventListener("submit", (event) => {

            event.preventDefault();

            const email = document.getElementById("email").value.trim();
            const password = passwordInput.value;

            message.textContent = "";
            message.style.color = "#ff7777";

            // EMPTY FIELD VALIDATION
            if (!email || !password) {

                message.textContent = "Please enter all required fields.";
                return;

            }

            // EMAIL VALIDATION
            const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

            if (!emailPattern.test(email)) {

                message.textContent = "Please enter a valid email address.";
                return;

            }

            // PASSWORD VALIDATION
            if (password.length < 8) {

                message.textContent = "Password must contain at least 8 characters.";
                return;

            }

            // FIREBASE WILL BE CONNECTED IN THE NEXT PHASE
            message.style.color = "#b88be3";

            message.textContent =
                "Form validated! Authentication integration is coming next.";

        });

    }


    // FORGOT PASSWORD
    if (forgotPassword) {

        forgotPassword.addEventListener("click", (event) => {

            event.preventDefault();

            const email = document.getElementById("email").value.trim();

            if (!email) {

                message.style.color = "#ff7777";
                message.textContent =
                    "Please enter your email address first.";

                return;

            }

            message.style.color = "#b88be3";

            message.textContent =
                "Password reset will be available after Firebase integration.";

        });

    }

});