import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import markdown

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-change-this-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///blog.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 邮件配置
app.config['MAIL_SERVER'] = 'smtp.qq.com'  # 以QQ邮箱为例
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'your_email@qq.com'  # 修改为你的邮箱
app.config['MAIL_PASSWORD'] = 'your_smtp_password'  # 修改为你的SMTP授权码
app.config['MAIL_DEFAULT_SENDER'] = 'your_email@qq.com'

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
mail = Mail(app)


# 数据库模型
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    bio = db.Column(db.Text, default='')  # 个人简介
    posts = db.relationship('Post', backref='author', lazy=True)
    comments = db.relationship('Comment', backref='admin_author', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    tags = db.Column(db.String(200))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=True)
    category = db.relationship('Category', backref='posts', lazy=True)

    @property
    def tag_list(self):
        if self.tags:
            return [tag.strip() for tag in self.tags.split(',')]
        return []


class Category(db.Model):
    """文章分类模型"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Category {self.name}>'


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    author_name = db.Column(db.String(100), nullable=False)
    author_email = db.Column(db.String(120), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)  # 回复的评论ID
    admin_author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # 管理员作者ID
    is_read = db.Column(db.Boolean, default=False)  # 是否已读（管理员）
    replies = db.relationship('Comment', backref=db.backref('parent', remote_side=[id]), lazy=True)
    post = db.relationship('Post', backref='comments_rel', lazy=True)  # 添加与Post的关系


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


# 路由
@app.route('/')
def index():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '', type=str)
    
    if search:
        posts = Post.query.filter(
            db.or_(
                Post.title.contains(search),
                Post.content.contains(search)
            )
        ).order_by(Post.created_at.desc()).paginate(page=page, per_page=10)
    else:
        posts = Post.query.order_by(Post.created_at.desc()).paginate(page=page, per_page=10)
    
    categories = Category.query.order_by(Category.name).all()
    return render_template('index.html', posts=posts, search=search, categories=categories)


@app.route('/post/<int:post_id>')
def post(post_id):
    post = Post.query.get_or_404(post_id)
    # 获取顶级评论（没有父评论的）
    top_comments = Comment.query.filter_by(post_id=post_id, parent_id=None).order_by(Comment.created_at.desc()).all()
    
    # 如果管理员登录，标记所有未读评论为已读
    if current_user.is_authenticated:
        unread_comments = Comment.query.filter_by(is_read=False).all()
        for comment in unread_comments:
            comment.is_read = True
        db.session.commit()
    
    return render_template('post.html', post=post, comments=top_comments)


@app.route('/category/<int:category_id>')
def posts_by_category(category_id):
    """按分类查看文章"""
    page = request.args.get('page', 1, type=int)
    category = Category.query.get_or_404(category_id)
    posts = Post.query.filter_by(category_id=category_id).order_by(Post.created_at.desc()).paginate(page=page, per_page=10)
    categories = Category.query.order_by(Category.name).all()
    return render_template('index.html', posts=posts, search='', categories=categories, current_category=category)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        flash('用户名或密码错误')
    
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))


@app.route('/admin/new', methods=['GET', 'POST'])
@login_required
def new_post():
    if request.method == 'POST':
        title = request.form.get('title')
        content = request.form.get('content')
        tags = request.form.get('tags')
        category_id = request.form.get('category_id', type=int)
        
        post = Post(
            title=title,
            content=content,
            tags=tags,
            category_id=category_id if category_id else None,
            author_id=current_user.id
        )
        db.session.add(post)
        db.session.commit()
        
        flash('文章创建成功！', 'success')
        return redirect(url_for('post', post_id=post.id))
    
    categories = Category.query.order_by(Category.name).all()
    return render_template('new_post.html', categories=categories)


@app.route('/admin/edit/<int:post_id>', methods=['GET', 'POST'])
@login_required
def edit_post(post_id):
    post = Post.query.get_or_404(post_id)
    
    if post.author_id != current_user.id:
        flash('无权编辑此文章', 'error')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        post.title = request.form.get('title')
        post.content = request.form.get('content')
        post.tags = request.form.get('tags')
        category_id = request.form.get('category_id', type=int)
        post.category_id = category_id if category_id else None
        db.session.commit()
        
        flash('文章更新成功！', 'success')
        return redirect(url_for('post', post_id=post.id))
    
    categories = Category.query.order_by(Category.name).all()
    return render_template('edit_post.html', post=post, categories=categories)


@app.route('/admin/delete/<int:post_id>', methods=['POST'])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    
    if post.author_id != current_user.id:
        flash('无权删除此文章')
        return redirect(url_for('index'))
    
    db.session.delete(post)
    db.session.commit()
    
    flash('文章已删除')
    return redirect(url_for('index'))


@app.route('/comment/<int:post_id>', methods=['POST'])
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    
    content = request.form.get('content')
    author_name = request.form.get('author_name')
    author_email = request.form.get('author_email')
    parent_id = request.form.get('parent_id', type=int)  # 回复的评论ID
    
    if content and author_name and author_email:
        comment = Comment(
            content=content,
            author_name=author_name,
            author_email=author_email,
            post_id=post_id,
            parent_id=parent_id
        )
        db.session.add(comment)
        db.session.commit()
        
        # 如果是回复评论，发送邮件通知
        if parent_id:
            parent_comment = Comment.query.get(parent_id)
            if parent_comment and parent_comment.author_email:
                try:
                    send_reply_notification(parent_comment.author_email, parent_comment.author_name, 
                                          post.title, author_name, content, url_for('post', post_id=post_id, _external=True))
                except Exception as e:
                    print(f'邮件发送失败: {e}')
        
        flash('评论发表成功！')
    
    return redirect(url_for('post', post_id=post_id))


@app.route('/tags/<tag>')
def posts_by_tag(tag):
    page = request.args.get('page', 1, type=int)
    posts = Post.query.filter(Post.tags.contains(tag)).order_by(Post.created_at.desc()).paginate(page=page, per_page=10)
    return render_template('index.html', posts=posts, tag=tag)


# 发送邮件通知
def send_reply_notification(to_email, to_name, post_title, replier_name, reply_content, post_url):
    """发送回复通知邮件"""
    subject = f'【博客回复提醒】{replier_name} 回复了你在《{post_title}》下的评论'
    html_body = f'''
    <html>
    <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; border-radius: 8px 8px 0 0;">
            <h2 style="margin: 0;">📧 博客评论回复通知</h2>
        </div>
        <div style="background: #f9f9f9; padding: 20px; border: 1px solid #ddd; border-top: none;">
            <p style="color: #333;">尊敬的 <strong>{to_name}</strong>：</p>
            <p style="color: #555; line-height: 1.8;">
                您好！<strong>{replier_name}</strong> 在文章 <strong>《{post_title}》</strong> 下回复了您的评论。
            </p>
            <div style="background: white; padding: 15px; border-left: 4px solid #667eea; margin: 20px 0;">
                <p style="color: #666; margin: 0;">回复内容：</p>
                <p style="color: #333; margin: 10px 0 0 0;">{reply_content[:200]}{'...' if len(reply_content) > 200 else ''}</p>
            </div>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{post_url}" style="display: inline-block; padding: 12px 30px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; text-decoration: none; border-radius: 5px; font-weight: bold;">查看完整回复</a>
            </div>
            <p style="color: #999; font-size: 12px; margin-top: 30px; padding-top: 20px; border-top: 1px solid #ddd;">
                此邮件由博客系统自动发送，请勿直接回复。
            </p>
        </div>
    </body>
    </html>
    '''
    
    msg = Message(subject=subject, recipients=[to_email], html=html_body)
    mail.send(msg)


# 管理员删除评论
@app.route('/admin/comment/delete/<int:comment_id>', methods=['POST'])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    db.session.delete(comment)
    db.session.commit()
    flash('评论已删除')
    return redirect(url_for('post', post_id=comment.post_id))


# 管理员个人中心
@app.route('/admin/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)


# 编辑个人信息
@app.route('/admin/profile/edit')
@login_required
def edit_profile():
    return render_template('edit_profile.html', user=current_user)


# 更新基本信息（不需要密码验证）
@app.route('/admin/profile/update_basic', methods=['POST'])
@login_required
def update_basic_info():
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip()
    bio = request.form.get('bio', '').strip()
    
    # 更新用户名（如果填写了）
    if username and username != current_user.username:
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('用户名已被使用', 'error')
            return redirect(url_for('edit_profile'))
        current_user.username = username
    
    # 更新邮箱（如果填写了）
    if email and email != current_user.email:
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('邮箱已被使用', 'error')
            return redirect(url_for('edit_profile'))
        current_user.email = email
    
    # 更新个人简介（总是更新，可以为空）
    current_user.bio = bio
    
    db.session.commit()
    flash('基本信息更新成功！', 'success')
    return redirect(url_for('edit_profile'))


# 修改密码（需要密码验证）
@app.route('/admin/profile/change_password', methods=['POST'])
@login_required
def change_password():
    current_password = request.form.get('current_password', '').strip()
    new_password = request.form.get('new_password', '').strip()
    confirm_password = request.form.get('confirm_password', '').strip()
    
    # 验证当前密码
    if not current_user.check_password(current_password):
        flash('当前密码错误', 'error')
        return redirect(url_for('edit_profile'))
    
    # 验证新密码
    if new_password != confirm_password:
        flash('两次输入的新密码不一致', 'error')
        return redirect(url_for('edit_profile'))
    
    if len(new_password) < 6:
        flash('密码长度至少为6位', 'error')
        return redirect(url_for('edit_profile'))
    
    current_user.set_password(new_password)
    db.session.commit()
    flash('密码修改成功！', 'success')
    return redirect(url_for('edit_profile'))


# 评论信箱
@app.route('/admin/inbox')
@login_required
def inbox():
    # 获取所有评论，按时间倒序
    comments = Comment.query.order_by(Comment.created_at.desc()).all()
    return render_template('inbox.html', comments=comments)


# 获取未读评论数量（用于显示通知）
@app.context_processor
def utility_processor():
    def get_unread_count():
        if current_user.is_authenticated:
            return Comment.query.filter_by(is_read=False).count()
        return 0
    
    def get_admin_bio():
        """获取管理员的个人简介"""
        admin = User.query.filter_by(username='admin').first()
        if admin and admin.bio:
            return markdown.markdown(admin.bio, extensions=['extra', 'codehilite'])
        return None
    
    return dict(get_unread_count=get_unread_count, get_admin_bio=get_admin_bio)


# 自定义markdown过滤器
@app.template_filter('markdown')
def markdown_filter(text):
    if text:
        return markdown.markdown(text, extensions=['extra', 'codehilite'])
    return ''


# ==================== 分类管理路由 ====================

# 分类列表页面
@app.route('/admin/categories')
@login_required
def manage_categories():
    categories = Category.query.order_by(Category.created_at.desc()).all()
    return render_template('categories.html', categories=categories)


# 创建分类
@app.route('/admin/category/new', methods=['POST'])
@login_required
def new_category():
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    
    if not name:
        flash('分类名称不能为空', 'error')
        return redirect(url_for('manage_categories'))
    
    # 检查是否已存在
    if Category.query.filter_by(name=name).first():
        flash('该分类已存在', 'error')
        return redirect(url_for('manage_categories'))
    
    category = Category(name=name, description=description)
    db.session.add(category)
    db.session.commit()
    flash('分类创建成功！', 'success')
    return redirect(url_for('manage_categories'))


# 删除分类
@app.route('/admin/category/delete/<int:category_id>', methods=['POST'])
@login_required
def delete_category(category_id):
    category = Category.query.get_or_404(category_id)
    
    # 检查是否有文章使用该分类
    if category.posts:
        flash('该分类下有文章，无法删除。请先将文章移动到其他分类或无分类。', 'error')
        return redirect(url_for('manage_categories'))
    
    db.session.delete(category)
    db.session.commit()
    flash('分类已删除', 'success')
    return redirect(url_for('manage_categories'))


# 初始化数据库和创建管理员用户
def init_db():
    with app.app_context():
        db.create_all()
        
        # 检查是否已有任何用户，如果有则跳过初始化
        user_count = User.query.count()
        if user_count > 0:
            print(f'数据库已初始化，共有 {user_count} 个用户')
            # 仍然检查并创建默认分类
            default_categories = [
                ('技术分享', '编程技术、开发经验等技术相关文章'),
                ('学习笔记', '学习过程中的笔记和心得'),
                ('生活随笔', '生活中的感悟和记录'),
                ('项目实战', '实际项目的经验和总结')
            ]
            
            created_count = 0
            for cat_name, cat_desc in default_categories:
                if not Category.query.filter_by(name=cat_name).first():
                    category = Category(name=cat_name, description=cat_desc)
                    db.session.add(category)
                    created_count += 1
            
            if created_count > 0:
                db.session.commit()
                print(f'已创建 {created_count} 个默认分类')
            else:
                print('默认分类已存在')
            return
        
        # 首次运行，创建管理员账户
        admin = User(username='admin', email='admin@example.com')
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.commit()
        print('管理员账户已创建：用户名=admin, 密码=admin123')
        
        # 创建默认分类
        default_categories = [
            ('技术分享', '编程技术、开发经验等技术相关文章'),
            ('学习笔记', '学习过程中的笔记和心得'),
            ('生活随笔', '生活中的感悟和记录'),
            ('项目实战', '实际项目的经验和总结')
        ]
        
        for cat_name, cat_desc in default_categories:
            category = Category(name=cat_name, description=cat_desc)
            db.session.add(category)
        
        db.session.commit()
        print('默认分类已创建')


if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
