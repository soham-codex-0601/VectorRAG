// =========================================================
// VECTORRAG PAYMENT SERVER
// RAZORPAY + FIREBASE AUTHENTICATION
// =========================================================

require("dotenv").config();

const express = require("express");
const cors = require("cors");
const Razorpay = require("razorpay");
const crypto = require("crypto");

const { initializeApp, cert } = require("firebase-admin/app");
const { getAuth } = require("firebase-admin/auth");
const { getFirestore, FieldValue } = require("firebase-admin/firestore");

const serviceAccount = require("./serviceAccountKey.json");

const firebaseApp = initializeApp({
    credential: cert(serviceAccount)
});

const db = getFirestore(firebaseApp);

const app = express();

app.use(cors());
app.use(express.json());


// =========================================================
// RAZORPAY CONFIGURATION
// =========================================================

const razorpay = new Razorpay({
    key_id: process.env.RAZORPAY_KEY_ID,
    key_secret: process.env.RAZORPAY_KEY_SECRET
});


// =========================================================
// SUBSCRIPTION PLANS
// AMOUNTS ARE IN PAISE
// =========================================================

const plans = {
    Pro: 29900,
    Plus: 99900
};


// =========================================================
// FIREBASE AUTHENTICATION MIDDLEWARE
// =========================================================

async function verifyFirebaseToken(req, res, next) {

    try {

        const authHeader = req.headers.authorization;

        if (!authHeader || !authHeader.startsWith("Bearer ")) {
            return res.status(401).json({
                success: false,
                message: "Authentication required"
            });
        }

        const token = authHeader.split("Bearer ")[1];

        const decodedToken = await getAuth().verifyIdToken(token);
        if (!decodedToken.email_verified) {
            return res.status(403).json({
                success: false,
                message: "Please verify your email first"
            });
        }

        req.user = decodedToken;

        next();

    } catch (error) {

        console.error("Authentication error:", error.message);

        return res.status(401).json({
            success: false,
            message: "Invalid authentication token"
        });

    }

}


// =========================================================
// SERVER STATUS
// =========================================================

app.get("/", (req, res) => {

    res.json({
        success: true,
        message: "VectorRAG Payment Server is running"
    });

});


app.get("/api/payment/status", (req, res) => {

    res.json({
        success: true,

        razorpayConfigured: Boolean(
            process.env.RAZORPAY_KEY_ID &&
            process.env.RAZORPAY_KEY_SECRET
        )

    });

});


// =========================================================
// CREATE RAZORPAY PAYMENT ORDER
// =========================================================

app.post(
    "/api/payment/create-order",
    verifyFirebaseToken,
    async (req, res) => {

        try {

            const { plan } = req.body;

            if (!plans[plan]) {
                return res.status(400).json({
                    success: false,
                    message: "Invalid subscription plan"
                });
            }

            const amount = plans[plan];

            // Create Razorpay order

            const order = await razorpay.orders.create({

                amount: amount,

                currency: "INR",

                receipt: `VR-${plan}-${Date.now()}`

            });


            // Save pending order in Firestore

            await db.collection("paymentOrders").doc(order.id).set({

                orderId: order.id,

                uid: req.user.uid,

                email: req.user.email,

                plan: plan,

                amount: amount,

                currency: "INR",

                status: "pending",

                createdAt: FieldValue.serverTimestamp()
            });


            res.json({

                success: true,

                orderId: order.id,

                amount: order.amount,

                currency: order.currency,

                plan: plan,

                keyId: process.env.RAZORPAY_KEY_ID

            });

} catch (error) {

    console.error("========== RAZORPAY ORDER ERROR ==========");
    console.error("Message:", error.message);
    console.error("Status Code:", error.statusCode);
    console.error("Error Code:", error.error?.code);
    console.error("Description:", error.error?.description);
    console.error("Full Error:", JSON.stringify(error, null, 2));
    console.error("==========================================");

    res.status(500).json({
        success: false,
        message: "Unable to create payment order",
        error: error.error?.description || error.message
    });

}

    }
);


// =========================================================
// VERIFY RAZORPAY PAYMENT
// =========================================================

app.post(
    "/api/payment/verify-payment",
    verifyFirebaseToken,
    async (req, res) => {

        try {

            const {
                razorpay_order_id,
                razorpay_payment_id,
                razorpay_signature
            } = req.body;


            if (
                !razorpay_order_id ||
                !razorpay_payment_id ||
                !razorpay_signature
            ) {

                return res.status(400).json({

                    success: false,

                    message: "Payment verification details are missing"

                });

            }


            // Find original order

            const orderRef = db
                .collection("paymentOrders")
                .doc(razorpay_order_id);

            const orderSnapshot = await orderRef.get();


            if (!orderSnapshot.exists) {

                return res.status(404).json({

                    success: false,

                    message: "Payment order not found"

                });

            }


            const orderData = orderSnapshot.data();


            // Verify order belongs to logged-in user

            if (orderData.uid !== req.user.uid) {

                return res.status(403).json({

                    success: false,

                    message: "This payment order does not belong to your account"

                });

            }


            // Verify Razorpay signature

            const generatedSignature = crypto
                .createHmac("sha256", process.env.RAZORPAY_KEY_SECRET)
                .update(`${razorpay_order_id}|${razorpay_payment_id}`)
                .digest("hex");

            const receivedSignature = Buffer.from(razorpay_signature, "hex");
            const expectedSignature = Buffer.from(generatedSignature, "hex");

            if (
                receivedSignature.length !== expectedSignature.length ||
                !crypto.timingSafeEqual(receivedSignature, expectedSignature)
            ) {

                return res.status(400).json({

                    success: false,

                    message: "Invalid payment signature"

                });

            }


            // Fetch payment directly from Razorpay

            const payment = await razorpay.payments.fetch(
                razorpay_payment_id
            );


            // Verify payment details

            if (
                payment.order_id !== razorpay_order_id ||
                payment.amount !== orderData.amount ||
                payment.currency !== orderData.currency
            ) {

                return res.status(400).json({

                    success: false,

                    message: "Payment details do not match the original order"

                });

            }


            if (payment.status !== "captured") {

                return res.status(409).json({

                    success: false,

                    message: "Payment has not been captured yet. Please contact support if money was deducted."

                });

            }


            // Save verified payment in Firestore

            const paymentRef = db
                .collection("payments")
                .doc(razorpay_payment_id);

            await db.runTransaction(async (transaction) => {

                const latestOrder = await transaction.get(orderRef);

                if (!latestOrder.exists) {
                    throw new Error("Payment order no longer exists");
                }

                const latestOrderData = latestOrder.data();

                if (latestOrderData.uid !== req.user.uid) {
                    throw new Error("Payment order ownership mismatch");
                }

                if (latestOrderData.status === "paid") {

                    if (latestOrderData.paymentId !== razorpay_payment_id) {
                        throw new Error("Order has already been paid using another payment");
                    }

                    return;

                }

                transaction.set(paymentRef, {

                    paymentId: razorpay_payment_id,

                    orderId: razorpay_order_id,

                    uid: req.user.uid,

                    email: req.user.email,

                    plan: orderData.plan,

                    amount: payment.amount,

                    currency: payment.currency,

                    status: "captured",

                    createdAt: admin.firestore.FieldValue.serverTimestamp()

                });

                transaction.update(orderRef, {

                    status: "paid",

                    paymentId: razorpay_payment_id,

                    paidAt: admin.firestore.FieldValue.serverTimestamp()

                });

            });


            res.json({

                success: true,

                message: "Payment successfully verified",

                paymentId: razorpay_payment_id,

                plan: orderData.plan,

                amount: payment.amount,

                email: req.user.email

            });


        } catch (error) {

            console.error("Payment verification error:", error);

            res.status(500).json({

                success: false,

                message: "Unable to verify payment. Please contact support if money was deducted."

            });

        }

    }
);


// =========================================================
// START SERVER
// =========================================================

const PORT = process.env.PORT || 5000;

app.listen(PORT, () => {

    console.log(`VectorRAG Payment Server running on port ${PORT}`);

});