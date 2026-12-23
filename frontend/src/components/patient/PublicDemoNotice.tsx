import type { LangCode } from "../../lib/i18n";

// Shown on the public demo only. Its board can be opened by anyone, so a visitor
// has to know that before typing, and in the language they just picked.
const TEXT: Record<LangCode, string> = {
  en: "This is a public demo, not a hospital. Please make up a name and details, because other visitors can see what you enter. In a real emergency, call your local emergency number.",
  es: "Esto es una demostración pública, no un hospital. Inventa un nombre y unos datos, porque otros visitantes pueden ver lo que escribas. En una emergencia real, llama al número de emergencias de tu zona.",
  zh: "这是公开演示，不是医院。请使用虚构的姓名和信息，因为其他访客可以看到您输入的内容。如遇真正的紧急情况，请拨打当地急救电话。",
  hi: "यह एक सार्वजनिक डेमो है, अस्पताल नहीं। कृपया काल्पनिक नाम और जानकारी डालें, क्योंकि दूसरे लोग आपकी लिखी जानकारी देख सकते हैं। असली आपात स्थिति में अपने स्थानीय आपातकालीन नंबर पर कॉल करें।",
  ar: "هذا عرض تجريبي عام وليس مستشفى. يُرجى استخدام اسم ومعلومات وهمية، لأن الزوار الآخرين يمكنهم رؤية ما تكتبه. في حالة الطوارئ الحقيقية، اتصل برقم الطوارئ المحلي.",
  fr: "Ceci est une démo publique, pas un hôpital. Inventez un nom et des informations, car les autres visiteurs peuvent voir ce que vous saisissez. En cas d'urgence réelle, appelez le numéro d'urgence local.",
  pt: "Esta é uma demonstração pública, não um hospital. Invente um nome e dados, pois outros visitantes podem ver o que você digitar. Em uma emergência real, ligue para o número de emergência local.",
  ru: "Это публичная демонстрация, а не больница. Укажите вымышленные имя и данные: их могут увидеть другие посетители. В реальной экстренной ситуации звоните в местную службу спасения.",
  ja: "これは公開デモであり、病院ではありません。入力内容は他の訪問者にも見えるため、架空の名前と情報を使ってください。本当の緊急時は、地域の緊急通報番号に電話してください。",
  ko: "이곳은 공개 데모이며 병원이 아닙니다. 다른 방문자가 입력 내용을 볼 수 있으니 가상의 이름과 정보를 사용해 주세요. 실제 응급 상황에서는 지역 응급 전화번호로 전화하세요.",
  vi: "Đây là bản demo công khai, không phải bệnh viện. Hãy dùng tên và thông tin tự đặt, vì khách truy cập khác có thể thấy những gì bạn nhập. Nếu có trường hợp khẩn cấp thật, hãy gọi số cấp cứu tại địa phương.",
  de: "Dies ist eine öffentliche Demo, kein Krankenhaus. Bitte erfinde Namen und Angaben, denn andere Besucher können deine Eingaben sehen. Rufe in einem echten Notfall die örtliche Notrufnummer an.",
  it: "Questa è una demo pubblica, non un ospedale. Inventa un nome e dei dati, perché gli altri visitatori possono vedere ciò che inserisci. In una vera emergenza, chiama il numero di emergenza locale.",
  tr: "Bu herkese açık bir demodur, hastane değildir. Yazdıklarınızı diğer ziyaretçiler görebileceği için lütfen uydurma bir ad ve bilgi kullanın. Gerçek bir acil durumda yerel acil numarayı arayın.",
  pl: "To publiczna wersja demo, a nie szpital. Podaj zmyślone imię i dane, bo inni odwiedzający mogą zobaczyć, co wpisujesz. W prawdziwym nagłym wypadku zadzwoń pod lokalny numer alarmowy.",
  fa: "این یک نسخهٔ نمایشی عمومی است، نه بیمارستان. لطفاً نام و اطلاعات ساختگی وارد کنید، چون بازدیدکنندگان دیگر می‌توانند نوشتهٔ شما را ببینند. در وضعیت اضطراری واقعی با شمارهٔ اورژانس محل خود تماس بگیرید.",
  ur: "یہ ایک عوامی ڈیمو ہے، ہسپتال نہیں۔ براہ کرم فرضی نام اور معلومات لکھیں، کیونکہ دوسرے لوگ آپ کی لکھی ہوئی باتیں دیکھ سکتے ہیں۔ حقیقی ہنگامی صورت میں اپنے مقامی ہنگامی نمبر پر کال کریں۔",
  id: "Ini demo publik, bukan rumah sakit. Gunakan nama dan data karangan, karena pengunjung lain dapat melihat yang Anda masukkan. Dalam keadaan darurat sungguhan, hubungi nomor darurat setempat.",
  tl: "Ito ay pampublikong demo, hindi ospital. Gumamit ng gawa-gawang pangalan at detalye, dahil makikita ng ibang bisita ang ilalagay mo. Sa totoong emergency, tumawag sa lokal na emergency number.",
  bn: "এটি একটি সর্বজনীন ডেমো, হাসপাতাল নয়। অনুগ্রহ করে বানানো নাম ও তথ্য দিন, কারণ অন্য দর্শকরা আপনার লেখা দেখতে পারেন। সত্যিকারের জরুরি অবস্থায় আপনার স্থানীয় জরুরি নম্বরে ফোন করুন।",
};

export function PublicDemoNotice({ language }: { language: LangCode }) {
  return (
    <p
      role="note"
      className="rounded-lg border border-[#B7791F]/40 bg-[#FFF8E6] px-4 py-3 text-[14px] leading-relaxed text-ink"
    >
      {TEXT[language]}
    </p>
  );
}
