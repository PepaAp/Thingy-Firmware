/* Capture a shortcut only when the editor has explicitly enabled recording. */
(function(root,factory){
 const api=factory();
 if(typeof module==="object"&&module.exports)module.exports=api;else root.ThingyInput=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
 const modifiers=new Set(["Control","Alt","Shift","Meta","OS","AltGraph"]);
 const names={Enter:"ENTER",Tab:"TAB",Escape:"ESC",Esc:"ESC"," ":"SPACE",Spacebar:"SPACE",Backspace:"BACKSPACE",Delete:"DELETE",ArrowUp:"UP",ArrowDown:"DOWN",ArrowLeft:"LEFT",ArrowRight:"RIGHT",Home:"HOME",End:"END",PageUp:"PAGEUP",PageDown:"PAGEDOWN",AudioVolumeUp:"VOLUMEUP",AudioVolumeDown:"VOLUMEDOWN",AudioVolumeMute:"MUTE",MediaPlayPause:"PLAYPAUSE",MediaTrackNext:"NEXTTRACK",MediaTrackPrevious:"PREVTRACK"};
 function shortcut(e){
  const mods=[];if(e.ctrlKey)mods.push("CTRL");if(e.altKey)mods.push("ALT");if(e.shiftKey)mods.push("SHIFT");if(e.metaKey)mods.push("WIN");
  if(e.getModifierState&&e.getModifierState("AltGraph"))return {state:"unsupported",value:"",display:"AltGr is not supported. Try Ctrl+Alt."};
  if(modifiers.has(e.key))return {state:"waiting",value:"",display:mods.join("+")||"Press a key combination"};
  let key=names[e.key];
  if(!key&&/^[a-zA-Z0-9]$/.test(e.key||""))key=e.key.toUpperCase();
  if(!key&&/^F(?:[1-9]|1[0-2])$/.test(e.key||""))key=e.key;
  // Keyboard layouts can emit punctuation/control codes for shifted alphanumeric keys.
  if(!key&&/^Key[A-Z]$/.test(e.code||""))key=e.code.slice(3);
  if(!key&&/^Digit[0-9]$/.test(e.code||""))key=e.code.slice(5);
  if(!key)return {state:"unsupported",value:"",display:"That key is not supported. Try another shortcut."};
  const value=[...mods,key].join("+");return {state:"recorded",value,display:value};
 }
 function clipboardImages(event){
  const d=event.clipboardData;if(!d)return [];
  const files=Array.from(d.files||[]).filter(f=>f.type.startsWith("image/"));
  return files.length?files:Array.from(d.items||[]).filter(i=>i.kind==="file"&&i.type.startsWith("image/")).map(i=>i.getAsFile()).filter(Boolean);
 }
 return {shortcut,clipboardImages};
});
