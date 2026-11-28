export function UserMessage({ text }: { text: string }) {
  return (
    <div className="msg msg--user">
      <p className="msg__bubble">{text}</p>
    </div>
  );
}
