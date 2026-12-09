const navItems = document.querySelectorAll('.nav-item');
const sections = document.querySelectorAll('.content');
const pageTitle = document.getElementById('pageTitle');
const sidebar = document.getElementById('sidebar');
const titles = {overview:'نمای کلی',servers:'سرورها',activity:'گزارش فعالیت',settings:'تنظیمات'};
function showPage(name){
  sections.forEach(section=>section.classList.toggle('hidden',section.id!==name));
  navItems.forEach(item=>item.classList.toggle('active',item.dataset.page===name));
  pageTitle.textContent=titles[name]||titles.overview;
  sidebar.classList.remove('open');
}
navItems.forEach(item=>item.addEventListener('click',()=>showPage(item.dataset.page)));
document.querySelectorAll('[data-goto]').forEach(link=>link.addEventListener('click',event=>{event.preventDefault();showPage(link.dataset.goto)}));
document.getElementById('menuToggle').addEventListener('click',()=>sidebar.classList.toggle('open'));
