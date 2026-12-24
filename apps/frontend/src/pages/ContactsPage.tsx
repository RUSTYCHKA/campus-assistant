import { ArrowRight, CircleHelp, Globe, MessageSquareText } from "lucide-react";
import { Link } from "react-router-dom";

export function ContactsPage() {
  return <div className="page-wrap contacts">
    <h1 className="page-heading">Контакты</h1>
    <p className="lead">Не нашли ответ у ассистента? Напишите в поддержку или откройте сайт университета.</p>
    <div className="list-stack narrow">
      <Link to="/tickets" className="list-card">
        <span className="list-icon"><CircleHelp size={28} strokeWidth={1.5} /></span>
        <span className="list-text"><b>Написать обращение</b><small>Куратор ответит в личном кабинете</small></span>
        <ArrowRight size={22} className="list-arrow" />
      </Link>
      <Link to="/chat" className="list-card">
        <span className="list-icon"><MessageSquareText size={28} strokeWidth={1.5} /></span>
        <span className="list-text"><b>Спросить ассистента</b><small>Ответ по документам и с источниками</small></span>
        <ArrowRight size={22} className="list-arrow" />
      </Link>
      <a href="https://mospolytech.ru" target="_blank" rel="noreferrer" className="list-card">
        <span className="list-icon"><Globe size={28} strokeWidth={1.5} /></span>
        <span className="list-text"><b>Сайт университета</b><small>mospolytech.ru</small></span>
        <ArrowRight size={22} className="list-arrow" />
      </a>
    </div>
  </div>;
}
