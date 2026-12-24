import { ArrowRight, FileText } from "lucide-react";
import { Link } from "react-router-dom";

const topics = [
  { title: "Справка об обучении", text: "Как заказать, сроки, форма", question: "Как заказать справку об обучении?" },
  { title: "Академический отпуск", text: "Условия и порядок оформления", question: "Как оформить академический отпуск?" },
  { title: "Перевод и восстановление", text: "Пошаговая инструкция", question: "Как перевестись или восстановиться в университете?" },
  { title: "Другие документы", text: "Заявления, доверенности, согласия", question: "Какие заявления и согласия можно оформить и где взять шаблоны?" },
];

export function DocumentsPage() {
  return <div className="page-wrap documents">
    <div className="documents-main">
      <h1 className="page-heading">Документы и справки</h1>
      <p className="lead">Инструкции, сроки и готовые шаблоны для студентов</p>
      <div className="list-stack">
        {topics.map((topic) => <Link key={topic.title} to="/chat" state={{ prefill: topic.question }} className="list-card">
          <span className="list-icon"><FileText size={28} strokeWidth={1.5} /></span>
          <span className="list-text"><b>{topic.title}</b><small>{topic.text}</small></span>
          <ArrowRight size={22} className="list-arrow" />
        </Link>)}
      </div>
    </div>
    <div className="documents-art" aria-hidden="true"><img src="/images/documents.png" alt="" /></div>
  </div>;
}
