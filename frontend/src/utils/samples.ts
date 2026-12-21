export interface SampleRequest {
  id: string;
  label: string;
  hint: string;
  text: string;
}

/**
 * Sample requests are realistic client messages that exercise different
 * strengths of the product: ambiguity, contradictions, exclusions, detail.
 * They are only pre-filled into the input — analysis is always real.
 */
export const SAMPLE_REQUESTS: SampleRequest[] = [
  {
    id: "bakery",
    label: "Bakery website",
    hint: "Vague brief with budget and urgency",
    text: "Hi, I run a small bakery in Pune and I need a modern website for it. It should look premium and be user-friendly. We want our menu, photos of cakes and a contact form on it. My budget is around 50k and we need it quickly. I want online payments also, but customers should not be able to pay through the website. Please contact me at owner@pune-bakery.example or 98765 43210.",
  },
  {
    id: "store",
    label: "Online store",
    hint: "E-commerce scope with exclusions",
    text: "We sell handmade candles online across India. We need an online store with a product catalogue, cart and checkout, UPI and card payments through Razorpay, shipping with tracking, and inventory management. Customers should be able to create accounts to view order history. We don't need a blog or a mobile app. Launch by 15 March 2026. Budget is Rs 1,20,000.",
  },
  {
    id: "portfolio",
    label: "Portfolio site",
    hint: "Detailed, clear request",
    text: "I am a wedding photographer and I need a clean portfolio website with a gallery of my best work, an about page and a contact form. I will provide all the photos and text myself. Use a warm, minimal style inspired by kinfolk.com. No blog and no online shop. Budget is Rs 25,000 and I want it live by 20 April 2026.",
  },
  {
    id: "mobile",
    label: "Mobile app",
    hint: "Booking app for Android and iOS",
    text: "I want to build a mobile app for my yoga studio on Android and iOS using Flutter. Students should sign up with phone OTP, book classes, get push notifications for reminders and pay for classes through Razorpay. It needs to be fast and scalable. We also need an admin panel for the studio staff.",
  },
  {
    id: "ai",
    label: "AI assistant",
    hint: "AI product with privacy questions",
    text: "We want an AI chatbot on our clinic website that answers patient questions using our uploaded PDF documents. It should use Google Gemini and show the source for each answer. Patients may share health details so privacy is important. The AI must be accurate and should not make up answers. Please advise on the cost.",
  },
  {
    id: "saas",
    label: "SaaS platform",
    hint: "Subscriptions, teams and roles",
    text: "We are building a SaaS platform for event planners. It needs user signup with email and Google login, event dashboards, vendor management and monthly subscription plans billed through Razorpay. Teams can invite members with admin and member roles. We want a 14-day free trial. We do not want a mobile app in phase one. Launch target is 1 September 2026 and the budget is Rs 4,50,000.",
  },
];
